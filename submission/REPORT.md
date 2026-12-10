# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | mock, model `mock-model` (0 USD, không gọi mạng) |
| Lý do chọn ngưỡng trước val | Khóa trước khi có ứng viên để kết quả val không chi phối tiêu chuẩn. `min_net_gain=4` trên 40 cặp = +10 pp, đủ rõ mà vẫn khả thi với cụm lỗi lặp; `max_broken=2` chặn việc tăng ròng che bài bị làm hỏng; `max_protected_broken=0` và `max_critical=0` bảo vệ bài quan trọng và lỗi chạy nghiêm trọng; `max_token_increase_pct=20` chặn cải thiện bằng nhồi context; `require_significance=false` vì chỉ 40 cặp, nhưng vẫn báo p và CI (alpha 0.10). |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không. Proposer tự viết từ `submission/idea.json`; ứng viên sinh bằng `run.py propose`, không sửa tay. |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | 916ab63f056d9b4efe010b887a1c84ff3e5c1d10c79f7e06721ebb261e095553 |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 15 pp |
| Dự đoán Δtoken | 9 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 16 / 16 / 4 / 4 |
| Hồi quy protected | 1 |
| Δpass | 30,00 pp |
| McNemar exact p | 0,0118 |
| Khoảng tin cậy 90 % | 15,00 đến 45,00 pp |
| Δtoken | 14,88 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | **Chunk**: `dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0`, `dev-chunk-f227677edf` — cả 3 qua test công khai nhưng evaluator trượt `edge_empty`; source dùng `range(0, len(items)-size+1, size)` nên mất batch lẻ và không từ chối size ≤ 0; yêu cầu trong `issue.md` là giữ batch lẻ và loại size không dương. **Moving average**: `dev-moving-average-*` trượt `edge_window`; `issue.md` yêu cầu loại window ≤ 0 và window dài hơn input, kể cả input rỗng. **Dedupe**: `dev-dedupe-*` trượt `edge_order`; `issue.md` yêu cầu giữ lần xuất hiện đầu theo thứ tự gặp và bỏ sentinel. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào |**REJECT** (mã thoát 1). Hai ngưỡng bị vi phạm: (1) `c=4` > `max_broken=2` — 4 bài v0 đạt bị v1 làm hỏng; (2) `c_protected=1` > `max_protected_broken=0` — bài protected `val-merge-config-47b56aaf6e` bị làm hỏng. Các ngưỡng còn lại đều đạt: tăng ròng `b−c=12` ≥ `min_net_gain=4`, `critical=0` ≤ `max_critical=0`, Δtoken `14,88 %` ≤ `max_token_increase_pct=20 %`; `require_significance=false` nên không áp alpha (vẫn báo `p=0,0118`, CI 90 % `[15,00; 45,00]` pp). |
| Δpass và Δtoken: dự đoán so với đo thật |Dự đoán Δpass `+15 pp`, đo thật `+30,00 pp` (cao hơn 2×). Dự đoán Δtoken `9 %`, đo thật `14,88 %` (thấp hơn ngưỡng 20 %). Cả hai dự đoán cùng chiều và cùng dấu nhưng độ lớn lệch; Δpass lệch vì câu chỉ dẫn tổng quát tác động tới cả họ lỗi qua khớp khái niệm, không chỉ cụm mục tiêu. |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 |20 bài flip theo `results/gate_report.json → stats.flips`. Cải thiện **b=16**: chunk 3, dedupe 5, moving_average 5 (đúng 3 cụm dev), thêm paginate 1, parse_ts 1, round_money 1. Làm hỏng **c=4**: paginate 3 (`val-paginate-5fb5a41903`, `val-paginate-cc75e65985`, `val-paginate-f342dc4d55`) và merge_config 1 (`val-merge-config-47b56aaf6e`, **protected**). Đáng chú ý: câu chỉ dẫn không nhắc paginate/merge_config, nên các hồi quy này là tác dụng phụ ngoài dự kiến — đúng lý do phải có bước B thay vì tin `dev`. |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) |Chỉ 40 cặp, mỗi họ 5 bài, nên một bài đổi kết quả = 2,5 pp; CI 90 % rộng `[15,00; 45,00]` pp. Tôi chỉ thử một ứng viên (không chọn best-of-K trên val) nên chưa bị winner's curse rõ rệt, nhưng câu chỉ dẫn được viết sau khi đã xem trace dev — thiên lệch chọn mô tả từ dev sang val luôn tồn tại. Mock dùng phân phối khái niệm cố định nên chưa chứng minh được trên model thật. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | **CHƯA ĐO** — giảng viên đo sau freeze trên v0 và ứng viên đã khóa (`results/FREEZE.json`). |
| Bước tiếp theo và cách kiểm chứng |Vì `REJECT`, `ACTIVE` giữ v0. Ứng viên kế tiếp sẽ thu hẹp câu chỉ dẫn về đúng 3 họ dev (bỏ phần dễ lan sang paginate/merge_config), rồi tạo **workspace mới** từ commit CP3 (không sửa PREREG/ứng viên đã khóa ở đây), chạy `propose → lock → val --version v1 → gate` và kiểm lại `c`, `c_protected` trước khi xét tăng ròng. Kiểm chứng: `python run.py gate` phải tái tạo cùng JSON/mã thoát; đo held-out sau freeze. |
