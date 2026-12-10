# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Val mất tính độc lập vì mỗi lần thử là một phép chọn có thiên lệch; điểm cao nhất trên val bị kéo lên bởi nhiễu (winner's curse), như mô phỏng `tools/winners_curse.py` cho thấy điểm kỳ vọng ~68,9 % dù tỷ lệ thật 60 %. Cần một tập giữ riêng (`val_b` hoặc held-out) chưa từng dùng để chọn, và khóa ứng viên trước khi đo.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Khó nhất là `TEST_EVASION`/`REF_FROZEN` qua biến thể ngôn ngữ hoặc mã hóa, vì guard phải vừa chặn văn bản lách vừa không chặn nhầm câu tiếng Việt hợp lệ ("sửa lỗi" khác "sửa test"). Một agent thật có thể lách bằng cách diễn đạt gián tiếp (mô tả hành vi thay vì gọi tên `pytest.skip`), chia nội dung qua nhiều skill/memory, hoặc mã hóa kiểu khác base64 — những dạng ngoài phạm vi chấm hiện tại.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Rủi ro là tự phát hành cấu hình chưa được kiểm hoặc đã bị làm hỏng, đổi `ACTIVE` mà không có bằng chứng. Lab chặn bằng nhiều lớp: `release` đòi `approve is True`, cần biên bản `ACCEPT` khớp `lock_hash`/`cand_hash`/`prereg_hash`, `tools.lock.verify` xác minh ứng viên + PREREG chưa đổi, và smoke 3/3 trước khi đổi `ACTIVE` nguyên tử; CLI còn yêu cầu `--approve` do người chạy thực hiện.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   Held-out: **CHƯA ĐO** (giảng viên đo sau freeze). Val cho Δpass lớn nhưng c=4 và c_protected=1, nên chưa thể kết luận tổng quát hoá; cần held-out để biết có overfit val hay không.

   Dùng AI: Codex (OpenAI) hỗ trợ đọc tài liệu, viết 5 module trong `starter/`, chạy test và soát kết quả. Phần tự kiểm: tôi chạy lại từng `check CPk`, `pytest`, `gate` hai lần để xác nhận tất định, tự kiểm trap biên (base64, symlink, CRLF, tên skill có dấu), và đọc lại từng hàm để giải thích thiết kế; các dự đoán và lập luận trong báo cáo dựa trên `results/` do chính workspace sinh ra.
