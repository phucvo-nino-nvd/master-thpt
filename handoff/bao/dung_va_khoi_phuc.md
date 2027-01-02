# MASTER THPT · Dựng, sao lưu và phục hồi

Dùng Bash từ gốc bản sao trên máy Linux riêng, chỉ với tài khoản và dữ liệu thử. **Dừng khi có lỗi.** Xem [kết quả diễn tập](dien_tap.md).

## 1. Lấy mã và tách dữ liệu

Đã thử trên Linux x86-64 với Git 2.56.1, Docker 29.10.2, BuildKit, Compose 5.8.1, curl, Node 24.24.0, npm 11.21.3, Python 3.14.10. Kiểm thử TypeScript cần Node 24. `snapshot.py` cần Python ≥ 3.11. Với WSL, dùng thư mục nhà Linux vì tên tệp có dấu hai chấm.

Lệnh dưới lấy đầu nhánh bàn giao. Khi nhóm chốt bản ghép, thay `SHA` bằng mã đầy đủ và kiểm lại. Chỉ dùng `umask 022` lúc lấy mã để UID thường đọc được image. Giữ `077` cho cấu hình và bản sao.

```bash
umask 077
read -r -p 'Kho Git của nhóm? ' NGUON
git clone --no-checkout "$NGUON" master-thpt-b11
cd master-thpt-b11
SHA=$(git rev-parse origin/feat/math-quality-deployment)
OLD=a04a0718a04ab829aa00f13bbc1df5b9615a5d70
(
  umask 022
  git switch --detach "$SHA"
)
test "$(git rev-parse HEAD)" = "$SHA"
git cat-file -e "$OLD^{commit}"
git status --short
```

`git status --short` phải trống. **Chỉ chép mẫu trước lần chạy đầu.** Git theo dõi `learner.db` và `item_bank.jsonl`. Tách dữ liệu chạy vào `WORK` và ghi lại đường dẫn.

```bash
WORK=$(mktemp -d "$HOME/master-thpt-b11.XXXXXX")
DATA="$WORK/artifacts"
ME="$(id -u):$(id -g)"
NAME=mthpt-thu-qa-b
IMAGE="$NAME:$SHA"
cp -a artifacts "$DATA"
printf 'Thư mục thử %s\n' "$WORK"
if [[ -e .env || -L .env ]]; then
  printf 'Giữ nguyên .env, kiểm tra trước khi dùng.\n' >&2
else
  cp .env.example .env && chmod 600 .env
fi
if [[ -e frontend/.env.local || -L frontend/.env.local ]]; then
  printf 'Giữ nguyên frontend/.env.local, kiểm tra trước khi dùng.\n' >&2
else
  cp frontend/.env.example frontend/.env.local && chmod 600 frontend/.env.local
fi
```

## 2. Cấu hình

Chỉ chỉnh tệp thử. Không ghi khóa vào Git hoặc log. Biến số để rỗng có thể làm API lỗi, hãy giữ mẫu hoặc bỏ hẳn.

| Biến trong `.env` | Cách dùng |
|---|---|
| `DATALAB_API_KEY`, `CLERK_JWKS_URL` | Bắt buộc khi khởi động. Thử với chuỗi giả không rỗng và URL cục bộ. Đọc đề, xác thực thật cần dịch vụ tương ứng. |
| `CLERK_WEBHOOK_SECRET` | Xác minh thông báo xóa tài khoản. |
| `OPENROUTER_API_KEY`, `OPENROUTER_BASE_URL` | Cần khóa khi gọi mô hình. Đổi URL không chặn hết mạng vì TypeSafe có đích riêng. |
| `OPENROUTER_TEACHER_MODEL`, `OPENROUTER_VERIFIER_MODEL`, `OPENROUTER_LEARNER_MODEL`, `OPENROUTER_AUTHOR_MODEL`, `OPENROUTER_CANONICAL_MODEL` | Đặt đúng tên cho dạy và chấm, kiểm, phân tích, soạn, gắn nhãn. Chấm theo đáp án có sẵn không cần mô hình. |
| `OPENROUTER_EXTRACT_MODEL`, `OPENROUTER_EMBEDDING_MODEL`, `OPENROUTER_LINK_MODEL`, `KG_OFFLINE` | Dùng đồ thị có sẵn. Khi dựng lại, hai mô hình sau có mặc định hoặc dùng chung. Chế độ ngoại tuyến cần bộ đệm và không chặn hết mạng. |
| `TAVILY_API_KEY` | Chỉ cần để tìm nguồn thật. |
| `VNPT_STT_TOKEN_ID`, `VNPT_STT_TOKEN_KEY`, `VNPT_STT_ACCESS_TOKEN` | Chép lời. Thiếu cấu hình trả 503. |
| `VNPT_TTS_TOKEN_ID`, `VNPT_TTS_TOKEN_KEY`, `VNPT_TTS_ACCESS_TOKEN` | Đọc to. Thiếu cấu hình trả 503. |
| `VNPT_SMARTREADER_TOKEN_ID`, `VNPT_SMARTREADER_TOKEN_KEY`, `VNPT_SMARTREADER_ACCESS_TOKEN` | SmartReader cần đủ bộ. Dùng Datalab cũng cần dịch vụ thật. |
| `VNPT_SMARTBOT_TOKEN_ID`, `VNPT_SMARTBOT_TOKEN_KEY`, `VNPT_SMARTBOT_ACCESS_TOKEN`, `VNPT_SMARTBOT_BOT_ID` | Để trống. Chat hiện dùng OpenRouter. |
| `LANGSMITH_TRACING`, `LANGSMITH_ENDPOINT`, `LANGSMITH_PROJECT`, `LANGSMITH_API_KEY` | Tắt theo dõi trong diễn tập. |
| `DOMAIN` | Compose nội suy cho Caddy, Docker cục bộ không cần. |

Trong `frontend/.env.local`, đặt `API_PROXY_TARGET` tới cổng 8120 để dựng được web. Bỏ `NEXT_PUBLIC_API_URL` để dùng `/api` cùng máy. `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` cần đúng định dạng, `CLERK_SECRET_KEY` cho middleware, `NEXT_PUBLIC_CLERK_PRO_PLAN_ID` cho gói Pro. `MOCK_ACCOUNT` chỉ giả lập giao diện. Đăng nhập vẫn cần Clerk và API vẫn xác thực. Bỏ `WORKERS_BUILD` khi chạy cục bộ. Đổi biến công khai hoặc đích chuyển tiếp phải dựng lại.

<details>
<summary>Thông số tinh chỉnh có mặc định</summary>

| Nhóm biến | Tác dụng |
| --- | --- |
| `CRAWLER_TIMEOUT`, `CRAWLER_MAX_PAGES`, `CRAWL_TOP_K`, `CRAWL_NODES`, `CRAWL_GRADES` | Tải và tìm đề |
| `MAX_GRADING_WORKERS`, `VERIFIER_TOOL_TURNS`, `SYMPY_MAX_LENGTH`, `SYMPY_DIGITS` | Luồng chấm, lượt kiểm, độ chính xác |
| `TAGGER_BATCH_SIZE`, `TAGGER_MIN_ALIAS_LENGTH`, `TAGGER_MAX_TAGS` | Gắn nhãn |
| `ERROR_CONFIDENCE_THRESHOLD`, `RECENT_ERROR_DAYS`, `TYPE_GAP_THRESHOLD` | Ngưỡng và thời gian tính lỗi |
| `MASTERY_INITIAL`, `MASTERY_CORRECT_RATE`, `MASTERY_INCORRECT_RATE`, `WEAK_THRESHOLD`, `MASTERED_THRESHOLD` | Mức thành thạo |
| `PRACTICE_CARD_LIMIT`, `PRACTICE_DURATION`, `PRACTICE_MIN_QUESTIONS`, `REVIEW_INTERVAL_DAYS`, `REVIEW_DAILY_LIMIT`, `REVIEW_RETENTION` | Bộ luyện và lịch ôn |
| `STATION_QUESTIONS`, `STAGE_QUESTIONS`, `PLACEMENT_QUESTIONS`, `STATION_PASS_RATE`, `OBSTACLE_QUESTIONS`, `SKIP_QUESTIONS` | Độ dài bài và ngưỡng qua trạm |
| `SEMANTIC_TOP_K`, `SEMANTIC_MIN_SIMILARITY`, `SEMANTIC_EMBEDDING_BATCH_SIZE`, `SEMANTIC_JUDGE_BATCH_SIZE`, `LINK_TOP_K`, `LINK_MIN_SIMILARITY`, `LINK_EMBEDDING_BATCH_SIZE` | Ngưỡng và cỡ đợt khi dựng đồ thị |

</details>

## 3. Dựng và kiểm tra

Dockerfile chốt digest Python 3.14.11 và uv 0.14.0. Cần mạng lấy image, gói và phông chữ. Không cần AI, OCR hay nhập lại đề.

**Chỉ khởi tạo bảng trên bản mẫu mới**, khi chưa có thư mục `history/`. Máy cũ mất dữ liệu phải phục hồi. Với lược đồ trước `a04a071`, so `PRAGMA table_info` và khóa chính. Hàng đợi thiếu `user_id` có thể bị xóa. Tiến độ thiếu `type` không ghi được. Chuyển riêng, đếm lại hàng, giữ nguồn chưa rõ chủ.

```bash
docker build -t "$IMAGE" backend
docker run --rm --network none "$IMAGE" uv pip freeze --system --exclude pip |
  diff -u backend/constraints.txt -
docker compose -p "$NAME" --env-file .env -f backend/docker-compose.yml config --quiet
docker run --rm --network none --user "$ME" \
  --mount "type=bind,src=$DATA,dst=/app/artifacts" "$IMAGE" python -c '
from pathlib import Path
from scripts.healthcheck import check_storage
from history.db import init_db as history
from roles.learner.db import init_db as learner
check_storage(Path("/app/artifacts"))
history()
learner()'
```

```bash
start_b11() {
  docker run -d --rm --name "$NAME" --user "$ME" --env-file .env \
    --mount "type=bind,src=$DATA,dst=/app/artifacts" \
    -p 127.0.0.1:8120:8000 "$1"
}
check_b11() {
  curl -fsS --retry 10 --retry-all-errors --retry-delay 1 --max-time 5 \
    -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8120/docs &&
  curl -sS --max-time 5 -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8120/api/history
}
start_b11 "$IMAGE"
check_b11
docker exec "$NAME" python scripts/healthcheck.py
docker exec "$NAME" python -m scripts.bank_coverage
```

Cần 200 cho `/docs`, 403 cho lịch sử chưa đăng nhập và đủ quyền ghi. Bản bàn giao có 279 câu, gắn đủ 260 câu hợp lệ, 423 liên kết. Kiểm lại sau mỗi lần đổi kho. Không xóa nhãn riêng `assignment:…` theo `invalid_links`. Kết quả chưa xác nhận đăng nhập, mô hình hay chất lượng Toán.

```bash
cd frontend
npm ci --no-audit --no-fund
npm run typecheck
find . -name '*.test.ts' -not -path './node_modules/*' -print0 | xargs -0 node --test
npm run build
node_modules/.bin/next start -H localhost -p 3120
```

Từ cửa sổ khác, cần lần lượt 200 và 403 như API trực tiếp.

```bash
curl -fsS -o /dev/null -w '%{http_code}\n' http://localhost:3120/
curl -sS -o /dev/null -w '%{http_code}\n' http://localhost:3120/api/history
```

Dừng Next.js bằng Ctrl+C, chạy `cd ..` tại cửa sổ ban đầu.

### Kiểm thử backend trong image

Dùng `.env` giả, tắt theo dõi. Chỉ bỏ `PLACEMENT_QUESTIONS` khi thử để dùng mặc định. Cài pytest riêng, chạy `tests/units` ngắt mạng trên bản sao vì có thể mở WAL.

```bash
sed '/^PLACEMENT_QUESTIONS=/d' .env > "$WORK/test.env"
cp -a artifacts "$WORK/test"
mkdir "$WORK/pytest"
docker run --rm --user "$ME" --mount "type=bind,src=$WORK/pytest,dst=/qa" \
  "$IMAGE" uv pip install --no-cache --target /qa pytest==9.2.0 pytest-xdist==3.9.0
docker run --rm --network none --user "$ME" --env-file "$WORK/test.env" \
  --mount "type=bind,src=$WORK/test,dst=/app/artifacts" \
  --mount "type=bind,src=$WORK/pytest,dst=/qa,readonly" \
  --mount "type=bind,src=$PWD/backend/tests,dst=/app/backend/tests,readonly" \
  --mount "type=bind,src=$PWD/.env.example,dst=/app/.env.example,readonly" \
  --mount "type=bind,src=$PWD/handoff/bao/pairs.csv,dst=/app/handoff/bao/pairs.csv,readonly" \
  --mount "type=bind,src=$PWD/frontend/public/guest,dst=/app/frontend/public/guest,readonly" \
  --workdir /qa "$IMAGE" python -m pytest -p no:cacheprovider -n 4 -q /app/backend/tests/units
```

Khi nâng gói, dựng theo `requirements.txt`, thử, xem `uv pip freeze --system --exclude pip` và cập nhật `constraints.txt` (74 phiên bản, không khóa mã băm). Khi vá nền, cập nhật digest. Dựng lại, so phiên bản và kiểm thử.

## 4. Dừng ghi và sao lưu

Ngừng nhận bài, chờ chấm và nạp đề xong, dừng mọi tiến trình ghi. Ghi SHA, ID image và mã lượt mẫu. Lưu riêng các yêu cầu xóa phát sinh sau mốc này. Hai tệp SQLite có WAL riêng. Chép riêng tệp chính có thể mất bài. Ba tệp không cùng giao dịch sao lưu.

```bash
docker inspect --format '{{.Image}}' "$NAME"
docker stop -t 310 "$NAME"
SNAP="$WORK/ban-$(date -u +%Y%m%dT%H%M%SZ)"
python3 backend/scripts/snapshot.py backup "$SNAP" --artifacts "$DATA"
python3 backend/scripts/snapshot.py verify "$SNAP"
cat "$SNAP/manifest.json"
EXTRA="$SNAP-nguon"
mkdir "$EXTRA"
cp -a "$DATA"/{data,knowledge_graph,textbooks} "$EXTRA/"
if [[ -f "$DATA/practice_pairs.csv" ]]; then cp -a "$DATA/practice_pairs.csv" "$EXTRA/"; fi
```

Mỗi lần dùng thư mục mới. Công cụ dùng SQLite Backup API, kiểm toàn vẹn, khóa ngoại, số hàng và đếm đối tượng JSON có ID khác rỗng. Giữ `EXTRA` cùng đợt, bí mật và chứng chỉ Caddy riêng. Mã hóa, giới hạn truy cập, kiểm SHA-256 của ba tệp theo bản kê tin cậy sau khi chuyển. Không gửi DB qua Git hoặc log.

## 5. Phục hồi khi máy chủ đã dừng

Dùng UID sở hữu dữ liệu. Kiểm dung lượng tạm và đường dẫn thực, kể cả liên kết tượng trưng. Thử ở thư mục mới trước.

```bash
RECOVERED="$WORK/phuc-hoi"
python3 backend/scripts/snapshot.py restore "$SNAP" --artifacts "$RECOVERED"
(
  for path in history/history.db learner/learner.db item_bank.jsonl; do
    cmp "$SNAP/$path" "$RECOVERED/$path" || exit 1
  done
)
```

Dừng nếu `cmp` báo khác. Thêm tài nguyên cùng đợt, kiểm quyền, cấu trúc câu và ID trùng.

```bash
cp -a "$EXTRA"/. "$RECOVERED/"
check_data_b11() {
  docker run --rm --network none --user "$ME" \
    --mount "type=bind,src=$1,dst=/app/artifacts" "$IMAGE" python -c '
from pathlib import Path
from knowledge.bank.main import Item
from scripts.healthcheck import check_storage
root = Path("/app/artifacts")
check_storage(root)
ids = [Item.model_validate_json(line).id for line in
       (root / "item_bank.jsonl").read_bytes().splitlines() if line.strip()]
if not ids or len(ids) != len(set(ids)):
    raise ValueError("Empty bank or duplicate IDs")
print(len(ids))'
}
check_data_b11 "$RECOVERED"
```

Ưu tiên `DATA="$RECOVERED"` và bỏ qua khối sau. **Nếu phải ghi đè**, lưu riêng hiện trạng kể cả WAL, kiểm lại đích, tài nguyên cùng đợt và chắc chắn mọi tệp đã đóng. Thiếu `--replace`, lệnh từ chối khi có tệp đích hoặc `-wal`, `-shm`, `-journal` cũ.

```bash
python3 backend/scripts/snapshot.py restore "$SNAP" --artifacts "$DATA" --replace
check_data_b11 "$DATA"
```

- **Nếu bị ngắt**, giữ máy dừng. Không xóa dấu `.restore-in-progress` để ép chạy. Giữ thư mục dữ liệu, `.restore-rescue/` và thư mục tạm. WAL có thể còn ở đích hoặc đi cùng tệp cứu hộ. Phục hồi đủ bộ sang thư mục mới. Chỉ dọn sau đối chiếu.
- **Trước khi mở API**, đối chiếu danh sách xóa tài khoản sau mốc sao lưu. Áp dụng lại `delete_user_history` trên bản bàn giao cho từng mã để dọn cả hai DB. Chỉ chặn mã vẫn để lại dữ liệu cũ. Thiếu danh sách tin cậy thì xác minh với bên quản lý tài khoản trước.

```bash
start_b11 "$IMAGE"
check_b11
docker exec "$NAME" python scripts/healthcheck.py
```

Đối chiếu số hàng, đáp án, điểm và mã lượt mẫu sau khi áp dụng lại các lần xóa, trước khi nhận bài.

### Chỉ cập nhật nhãn

`learner.db` chứa cả tiến độ. Không thay bằng tệp mẫu. Dừng, sao lưu, đối chiếu ID và thử trên bản phục hồi. Tạo `tags.json` ở gốc kho, ánh xạ từng ID câu cần đổi sang **toàn bộ** danh sách ID kiến thức đã duyệt.

```bash
docker run --rm --network none --user "$ME" \
  --mount "type=bind,src=$DATA,dst=/app/artifacts" \
  --mount "type=bind,src=$PWD/tags.json,dst=/tags.json,readonly" \
  "$IMAGE" python -c '
import json
from knowledge.bank.main import bank_rows
from roles.tagger.main import save_tags
tags = json.load(open("/tags.json", encoding="utf-8"))
if not isinstance(tags, dict) or not tags or tags.keys() - {q["id"] for q in bank_rows()}:
    raise ValueError("Check question IDs")
if not all(isinstance(v, list) and v for v in tags.values()):
    raise ValueError("Each question needs a list of tags")
print(save_tags(tags))'
```

`save_tags` kiểm ID và thay nhãn các câu đã nêu trong một giao dịch, không gọi AI. Chạy lại `scripts.bank_coverage` và so từng hàng `knowledge_state`, `mastery_history`, `error_state`. Giữ câu và hình phát sinh tại máy chạy.

## 6. Quay lui

Ưu tiên image đã lưu theo ID. Nếu dựng lại, làm trước khi dừng bản mới. `a04a071` chưa khóa gói nên kết quả có thể khác.

```bash
OLD_IMAGE="$NAME:$OLD"
git archive "$OLD:backend" | docker build -t "$OLD_IMAGE" -
```

Lặp bước 4. Thử tương thích lược đồ, ảnh và đồ thị trên bản phục hồi ở bước 5. Bản cũ không kiểm dấu phục hồi, hãy chạy `check_data_b11 "$DATA"` với image mới trước. Nếu đạt, chỉ thay image, giữ `DATA` trỏ đúng bộ đã dừng ghi.

```bash
start_b11 "$OLD_IMAGE"
check_b11
```

Bản cũ thiếu `scripts/healthcheck.py`. Gửi lại cùng tài khoản, `attempt_id` và nội dung. Chỉ được một lượt. Nếu lỗi, dừng, giữ riêng dữ liệu vừa thử và dùng lại image mới với dữ liệu tương thích. Lùi dữ liệu có thể mất bài sau mốc sao lưu. Nếu giao diện đổi, dựng frontend từ SHA tương ứng trên bản sao khác, giữ cấu hình thử.

## 7. Sự cố và triển khai

- **Web.** Lỗi `Cannot read properties of null (reading '1')` có thể do `next/font` tải Google Fonts. Kiểm DNS, mạng, proxy, thử lại `npm run build`, xem log tải phông. Dùng `localhost` nhất quán nếu trang treo ở địa chỉ số.
- **API.** Cổng có thể mở sớm. Xem `docker logs --tail 40 "$NAME"` tại máy, không chia sẻ log thô. Kiểm Datalab, Clerk. Nếu container tự xóa, chạy tiền cảnh.
- **Quyền ghi.** Kiểm `/app/artifacts`, dung lượng, UID/GID và thư mục cha cho WAL, SHM, tệp tạm. Image chạy root mặc định. Thử lại bằng UID chạy API và sao lưu, không mở quyền chung. Compose dùng `../artifacts`, `../.env` từ `backend/` và từ chối nguồn bị thiếu.
- **Dừng dịch vụ.** Chạy một tiến trình Uvicorn vì khóa, trạng thái và kết quả tạm ở RAM. Chấm chờ tối đa 300 giây. Hạn dừng 310 giây không bảo đảm lưu xong. Kiểm mã thoát, nhất là 137. Tra lịch sử hoặc `/api/exams/grading-status` bằng `attempt_id` trước khi gửi lại. Giữ nguyên mã lượt.
- **Caddy.** Chỉ công bố 80 và 443. HTTPS cần tên miền, DNS, cổng và volume `caddy_data`. `depends_on` chỉ xếp thứ tự, có thể gặp 502. `unless-stopped` xử lý tiến trình thoát. `unhealthy` không tự khởi động lại.
- **Đồng bộ.** `.github/workflows/backend.yml` cần `LIGHTSAIL_SSH_KEY`. Chỉ đồng bộ `backend/`, loại cấu hình riêng, môi trường Python, DB, `artifacts/` và `knowledge/graph/data/`. Tệp thêm ngoài danh sách loại trừ có thể bị xóa. Triển khai frontend, kho, nhãn, ảnh và đồ thị riêng.
- **Kiểm triển khai.** Workflow chỉ thử HTTPS `/docs`. Từ `backend/`, nếu `docker compose up --help` hỗ trợ, dùng `docker compose up -d --build --timeout 310 --wait --wait-timeout 150`. Nếu thiếu cờ, kiểm `healthy` bằng `docker compose ps`. Kiểm thêm HTTPS với hạn kết nối. Luôn dừng ghi, sao lưu trước triển khai và kiểm ba tệp cùng lượt mẫu trước khi nhận bài.
