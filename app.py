from flask import Flask, render_template, request, Response, jsonify
import requests
from requests.exceptions import ConnectionError as RequestsConnectionError, RequestException
from io import StringIO
import csv
import threading
import uuid
import time
from datetime import datetime, timezone, timedelta
import re

app = Flask(__name__)

API_BASE = "https://tb.anova.me"
MAX_PAGES = 5

JOBS: dict[str, dict] = {}
JOBS_LOCK = threading.Lock()

CN_TZ = timezone(timedelta(hours=8))


def _today_password() -> str:
    """Return today's access password in YYYYMMDD format (China time, UTC+8)."""
    return datetime.now(CN_TZ).strftime("%Y%m%d")


def _now_cn_str() -> str:
    """Return current China time as human-readable string."""
    return datetime.now(CN_TZ).strftime("%Y-%m-%d %H:%M:%S")


def _check_password() -> bool:
    pwd = (request.form.get("access_password") or "").strip()
    return pwd == _today_password()


def fetch_posts(method: str, user_value: str, fname: str | None, page: int = 1) -> dict:
    params: dict[str, str | int] = {"page": page}
    if fname:
        params["fname"] = fname
    params[method] = user_value

    url = f"{API_BASE}/getPostsNew"
    last_exc: Exception | None = None
    # 每一页请求最多重试 5 次，尽量缓解临时网络抖动或风控导致的短暂失败
    for attempt in range(5):
        try:
            resp = requests.get(url, params=params, timeout=10)
            resp.raise_for_status()
            data = resp.json()

            if "posts" not in data:
                msg = str(data.get("msg", ""))
                # 对于 "没有查询到回复." 等情况，视为正常的空结果页，用于结束抓取
                if "没有查询到回复" in msg or "没有查询到发言" in msg:
                    return {
                        "user": data.get("user", {}),
                        "posts": [],
                        "hasNext": 0,
                    }
                raise ValueError(msg or "接口返回错误，没有 posts 字段")

            return data
        except RequestsConnectionError as exc:  # 包含 ConnectionResetError(10054) 等
            last_exc = exc
            # 前 4 次失败都再试一次，最后一次仍失败则给出友好提示
            if attempt < 4:
                time.sleep(1.0)
                continue
            raise ValueError(
                "与 tb.anova.me 的连接被远程主机强制关闭，可能是对方暂时不可用或触发了风控，请稍后重试或适当减小最大页数。"
            ) from exc
        except RequestException as exc:
            last_exc = exc
            # 其他请求异常同样最多重试 5 次
            if attempt < 4:
                time.sleep(1.0)
                continue
            break

    # 其他请求异常
    raise ValueError(f"请求 tb.anova.me 失败：{last_exc}")


@app.route("/", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        if _check_password():
            return render_template("index.html", results=None, error=None, now_cn=_now_cn_str())
        return render_template("login.html", error="密码错误")

    # GET 方式首次访问时，显示密码输入界面
    return render_template("login.html", error=None)


def collect_all_posts(
    method: str,
    user_value: str,
    fname: str | None,
    max_pages: int = MAX_PAGES,
    all_pages: bool = False,
    progress_cb=None,
    cancel_cb=None,
    start_page: int = 1,
) -> tuple[dict, list[dict], int]:
    all_posts: list[dict] = []
    user_info: dict = {}
    current_page = start_page
    pages_fetched = 0

    while True:
        # 如果外部请求了取消，则直接停止后续抓取，返回当前已累积的数据
        if cancel_cb is not None and cancel_cb():
            break

        data = fetch_posts(method, user_value, fname, current_page)

        if not user_info:
            user_info = data.get("user", {}) or {}

        posts = data.get("posts") or []
        for p in posts:
            all_posts.append(
                {
                    "title": p.get("title", ""),
                    "reply": p.get("content", ""),
                    "href": p.get("href", ""),
                }
            )

        has_next = data.get("hasNext") == 1
        pages_fetched += 1

        if progress_cb is not None:
            # 将当前页新增的 posts 和用户信息传给进度回调，便于后台任务实时累积部分结果
            progress_cb(pages_fetched, len(all_posts), len(posts), posts, user_info)

        # 当前页处理完成后再次检查是否被请求取消
        if cancel_cb is not None and cancel_cb():
            break
        if not has_next:
            break
        if not all_pages and max_pages is not None and current_page >= max_pages:
            break

        current_page += 1

    return user_info, all_posts, pages_fetched


@app.route("/search", methods=["POST"])
def search():
    method = request.form.get("method", "username")
    user_value = (request.form.get("user") or "").strip()
    fname = (request.form.get("fname") or "").strip()
    max_pages_str = (request.form.get("max_pages") or "").strip()
    all_pages = (request.form.get("all_pages") or "") in ("1", "on", "true", "True")

    try:
        max_pages = int(max_pages_str) if max_pages_str else MAX_PAGES
        if max_pages <= 0:
            max_pages = MAX_PAGES
    except ValueError:
        max_pages = MAX_PAGES

    if not user_value:
        return render_template("index.html", results=None, error="请输入用户名 / UID / 昵称")

    try:
        user_info, posts, pages_fetched = collect_all_posts(
            method,
            user_value,
            fname,
            max_pages=max_pages,
            all_pages=all_pages,
        )
    except Exception as exc:  # noqa: BLE001
        return render_template("index.html", results=None, error=str(exc))

    results = {
        "user": user_info,
        "posts": posts,
        "count": len(posts),
        "method": method,
        "user_value": user_value,
        "fname": fname,
        "pages_fetched": pages_fetched,
        "max_pages": max_pages,
        "all_pages": all_pages,
    }

    return render_template("index.html", results=results, error=None, now_cn=_now_cn_str())


@app.route("/export", methods=["POST"])
def export_csv():
    method = request.form.get("method", "username")
    user_value = (request.form.get("user") or "").strip()
    fname = (request.form.get("fname") or "").strip()
    max_pages_str = (request.form.get("max_pages") or "").strip()
    all_pages = (request.form.get("all_pages") or "") in ("1", "on", "true", "True")

    try:
        max_pages = int(max_pages_str) if max_pages_str else MAX_PAGES
        if max_pages <= 0:
            max_pages = MAX_PAGES
    except ValueError:
        max_pages = MAX_PAGES

    if not user_value:
        return Response("缺少用户信息", status=400)

    try:
        user_info, posts, _pages_fetched = collect_all_posts(
            method,
            user_value,
            fname,
            max_pages=max_pages,
            all_pages=all_pages,
        )
    except Exception as exc:  # noqa: BLE001
        return Response(str(exc), status=500)

    si = StringIO()
    writer = csv.writer(si)

    writer.writerow(["标题", "回复内容", "链接"])
    for p in posts:
        writer.writerow([p.get("title", ""), p.get("reply", ""), p.get("href", "")])

    csv_bytes = si.getvalue().encode("utf-8-sig")

    display_name = (
        (user_info or {}).get("nickname")
        or (user_info or {}).get("name")
        or (user_info or {}).get("username")
        or str((user_info or {}).get("uid") or "user")
    )
    ts = time.strftime("%Y%m%d_%H%M%S", time.localtime())
    safe_name = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fa5_-]", "_", str(display_name))
    filename = f"{ts}_{safe_name}.csv"

    return Response(
        csv_bytes,
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@app.route("/export_txt", methods=["POST"])
def export_txt():
    method = request.form.get("method", "username")
    user_value = (request.form.get("user") or "").strip()
    fname = (request.form.get("fname") or "").strip()
    max_pages_str = (request.form.get("max_pages") or "").strip()
    all_pages = (request.form.get("all_pages") or "") in ("1", "on", "true", "True")

    try:
        max_pages = int(max_pages_str) if max_pages_str else MAX_PAGES
        if max_pages <= 0:
            max_pages = MAX_PAGES
    except ValueError:
        max_pages = MAX_PAGES

    if not user_value:
        return Response("缺少用户信息", status=400)

    try:
        user_info, posts, _pages_fetched = collect_all_posts(
            method,
            user_value,
            fname,
            max_pages=max_pages,
            all_pages=all_pages,
        )
    except Exception as exc:  # noqa: BLE001
        return Response(str(exc), status=500)

    header_lines: list[str] = []
    display_name_header = (
        (user_info or {}).get("nickname")
        or (user_info or {}).get("name")
        or (user_info or {}).get("username")
        or str((user_info or {}).get("uid") or user_value or "user")
    )
    uid_val = (user_info or {}).get("uid")
    if uid_val is not None:
        header_lines.append(f"用户: {display_name_header} (uid: {uid_val})")
    else:
        header_lines.append(f"用户: {display_name_header}")

    header_lines.append(f"查询方式: {method}, 查询值: {user_value}")
    if fname:
        header_lines.append(f"贴吧: {fname}")
    ts_display = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
    header_lines.append(f"查询时间: {ts_display}")
    header_lines.append("")

    data_lines: list[str] = []
    for idx, p in enumerate(posts, start=1):
        title = str(p.get("title", "") or "")
        href = str(p.get("href", "") or "")
        reply = str(p.get("reply", "") or "")

        # 将内部换行压缩为单个空格，去掉制表符，保证一条记录只占一行
        title_clean = " ".join(title.splitlines()).replace("\t", " ")
        reply_clean = " ".join(reply.splitlines()).replace("\t", " ")

        # 序号	链接	标题	内容
        line = f"{idx}\t{href}\t{title_clean}\t{reply_clean}"
        data_lines.append(line)

    all_lines = header_lines + data_lines
    txt_bytes = "\n".join(all_lines).encode("utf-8-sig")

    display_name = (
        (user_info or {}).get("nickname")
        or (user_info or {}).get("name")
        or (user_info or {}).get("username")
        or str((user_info or {}).get("uid") or "user")
    )
    ts = time.strftime("%Y%m%d_%H%M%S", time.localtime())
    safe_name = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fa5_-]", "_", str(display_name))
    filename = f"{ts}_{safe_name}.txt"

    return Response(
        txt_bytes,
        mimetype="text/plain; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


def _update_job_progress(
    job_id: str,
    pages_fetched: int,
    total_count: int,
    last_page_count: int,
    new_posts: list[dict] | None,
    user_info: dict | None,
) -> None:
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job:
            return
        if new_posts:
            normalized: list[dict] = []
            for p in new_posts:
                normalized.append(
                    {
                        "title": p.get("title", ""),
                        "reply": p.get("content", "") or p.get("reply", ""),
                        "href": p.get("href", ""),
                    }
                )
            existing = job.get("posts") or []
            existing.extend(normalized)
            job["posts"] = existing
        job["pages_fetched"] = pages_fetched
        job["count"] = len(job.get("posts") or [])
        if user_info and not job.get("user"):
            job["user"] = user_info


def _run_job(
    job_id: str,
    method: str,
    user_value: str,
    fname: str | None,
    max_pages: int,
    all_pages: bool,
    start_page: int = 1,
    base_pages: int = 0,
) -> None:
    try:
        with JOBS_LOCK:
            job = JOBS.get(job_id)
            if not job:
                return
            job["status"] = "running"

        def is_cancelled() -> bool:
            with JOBS_LOCK:
                j = JOBS.get(job_id)
                return bool(j and j.get("cancelled"))

        def progress_cb(
            pages_fetched: int,
            total_count: int,
            last_page_count: int,
            new_posts: list[dict] | None,
            user_info: dict | None,
        ) -> None:
            total_pages = (base_pages or 0) + pages_fetched
            _update_job_progress(job_id, total_pages, total_count, last_page_count, new_posts, user_info)

        user_info, posts, pages_fetched = collect_all_posts(
            method,
            user_value,
            fname,
            max_pages=max_pages,
            all_pages=all_pages,
            progress_cb=progress_cb,
            cancel_cb=is_cancelled,
            start_page=start_page,
        )

        with JOBS_LOCK:
            job = JOBS.get(job_id)
            if not job:
                return
            status = "stopped" if job.get("cancelled") else "done"
            total_pages = (base_pages or 0) + pages_fetched
            existing_posts = job.get("posts") or posts
            job.update(
                {
                    "status": status,
                    "user": user_info or job.get("user", {}),
                    "posts": existing_posts,
                    "pages_fetched": total_pages,
                    "count": len(existing_posts),
                    "all_pages": all_pages,
                }
            )
    except Exception as exc:  # noqa: BLE001
        with JOBS_LOCK:
            job = JOBS.get(job_id)
            if not job:
                return
            job["status"] = "error"
            job["error"] = str(exc)


@app.route("/api/start", methods=["POST"])
def api_start() -> Response:
    method = request.form.get("method", "username")
    user_value = (request.form.get("user") or "").strip()
    fname = (request.form.get("fname") or "").strip()
    max_pages_str = (request.form.get("max_pages") or "").strip()
    all_pages = (request.form.get("all_pages") or "") in ("1", "on", "true", "True")

    try:
        max_pages = int(max_pages_str) if max_pages_str else MAX_PAGES
        if max_pages <= 0:
            max_pages = MAX_PAGES
    except ValueError:
        max_pages = MAX_PAGES

    if not user_value:
        return jsonify({"error": "请输入用户名 / UID / 昵称"}), 400

    job_id = str(uuid.uuid4())
    with JOBS_LOCK:
        JOBS[job_id] = {
            "status": "pending",
            "pages_fetched": 0,
            "max_pages": max_pages,
            "count": 0,
            "all_pages": all_pages,
            "user_value": user_value,
            "method": method,
            "cancelled": False,
            "fname": fname,
        }

    t = threading.Thread(
        target=_run_job,
        args=(job_id, method, user_value, fname, max_pages, all_pages, 1, 0),
        daemon=True,
    )
    t.start()

    return jsonify({"job_id": job_id})


@app.route("/api/status", methods=["GET"])
def api_status() -> Response:
    job_id = request.args.get("job_id")
    if not job_id:
        return jsonify({"error": "缺少 job_id"}), 400

    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job:
            return jsonify({"error": "任务不存在"}), 404

        data: dict = {
            "status": job.get("status", "unknown"),
            "pages_fetched": job.get("pages_fetched", 0),
            "max_pages": job.get("max_pages", MAX_PAGES),
            "count": job.get("count", 0),
            "all_pages": job.get("all_pages", False),
            "user_value": job.get("user_value", ""),
            "method": job.get("method", ""),
            "cancelled": job.get("cancelled", False),
        }

        # 无论任务是否完成，都带上当前已抓到的用户信息和帖子列表，便于前端在出错时展示部分结果
        data["user"] = job.get("user", {})
        data["posts"] = job.get("posts", [])
        if data["status"] == "error":
            data["error"] = job.get("error", "")

    return jsonify(data)


@app.route("/api/stop", methods=["POST"])
def api_stop() -> Response:
    job_id = request.form.get("job_id")
    if not job_id:
        return jsonify({"error": "缺少 job_id"}), 400

    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job:
            return jsonify({"error": "任务不存在"}), 404
        job["cancelled"] = True

    return jsonify({"ok": True})


@app.route("/api/resume", methods=["POST"])
def api_resume() -> Response:
    job_id = request.form.get("job_id")
    if not job_id:
        return jsonify({"error": "缺少 job_id"}), 400

    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job:
            return jsonify({"error": "任务不存在"}), 404

        status = job.get("status")
        if status not in ("stopped", "error"):
            return jsonify({"error": "当前任务状态不支持继续抓取"}), 400

        method = job.get("method") or ""
        user_value = job.get("user_value") or ""
        fname = job.get("fname")
        max_pages = int(job.get("max_pages", MAX_PAGES) or MAX_PAGES)
        all_pages = bool(job.get("all_pages", False))
        pages_fetched = int(job.get("pages_fetched", 0) or 0)

        if not method or not user_value:
            return jsonify({"error": "任务缺少必要信息，无法继续抓取"}), 400

        if not all_pages and pages_fetched >= max_pages:
            return jsonify({"error": "该任务已达到设定的最大页数，无法继续抓取"}), 400

        # 重置状态，准备继续抓取
        job["cancelled"] = False
        job["status"] = "pending"

        start_page = pages_fetched + 1

    t = threading.Thread(
        target=_run_job,
        args=(job_id, method, user_value, fname, max_pages, all_pages, start_page, pages_fetched),
        daemon=True,
    )
    t.start()

    return jsonify({"job_id": job_id})
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
