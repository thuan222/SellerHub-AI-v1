# SellerHub-AI-v1 — bàn giao cập nhật 1.8

Ngày làm việc: 15/12/2026. Repo người dùng chỉ định: `thuan222/SellerHub-AI-v1`.
Nhánh bàn giao: `main`. Bản 1.8 kế thừa `7f0225b83bc3521dcfdc84488ffc6023ad7ae17f`. Bản code 1.7 từ `work/complete-mm2-pricing` đã được merge qua PR #1, commit `50e90f84cf2c1c4bd5e3f2f690a74a5a6249370e`, theo yêu cầu người dùng để pull về. Bắt đầu từ `main` tại `b0049b15f9859eac61b455e09c5e9a9383283443`.

## Trạng thái

**Đã hoàn thiện và kiểm chứng phần notebook xử lý dữ liệu/đối chiếu giá chỉ xem trước. Chưa hoàn thành hệ thống đồng bộ trực tiếp và tự đổi giá trên sàn.** Các phần chưa thể xác minh được nêu rõ bên dưới; không có tác vụ đang chạy nền sau khi bàn giao.

File chính vẫn là `SellerHub-AI-v1.1.ipynb` để nhập lại vào Kaggle thuận tiện. Giữ các mục hiện có và thêm bảng trạng thái cuối: tổng 33 cell (23 cell code), 48 set lịch sử, 6 ID ví dụ và đủ 67 báo giá mẫu supplier. Xóa metadata widget/model và lịch sử thực thi cũ, thêm ID cell ổn định; không sửa hoặc đưa file dữ liệu riêng của người dùng vào repo.

## Đã hoàn thành

- [x] Đọc đúng repo, source và phạm vi hiện có theo link người dùng; chia công việc engine, supplier và scanner cho các agent, rồi tích hợp vào cùng notebook.
- [x] Engine dùng tên shop `TheFlash247`, giữ vốn tồn kho riêng với giá supplier, thêm giới hạn biến động giá 30% mặc định cho thử nghiệm và chặn thay đổi vượt giới hạn.
- [x] Kiểm tra kiểu dữ liệu, số hữu hạn, độ chính xác, giới hạn số tiền/dòng, tỷ giá, giá hiện tại, stock, ID và set chưa xác minh; giá lỗi có lý do rõ ràng.
- [x] Thời điểm cần timezone và được so với giờ của lần chạy hiện tại. Link báo giá đúng nguồn HTTPS; URL có dạng thông tin đăng nhập bị loại và không bị in ra từ preview đầu vào.
- [x] Parser supplier giữ các mẫu hiện có, chặn số âm/sai, giá thiếu đơn vị, alias mâu thuẫn, link hoặc kiểu dữ liệu không phù hợp. File JSON rỗng do người dùng cung cấp không chuyển sang dữ liệu mẫu.
- [x] Xếp giá thấp nhất riêng theo nguồn và nhóm thời điểm; không cộng stock hay coi stock khai báo lớn hơn là đáng tin hơn. Phân tích nhập thêm giữ nguồn/thời điểm, loại shop mình và luôn là giả định chưa xác minh.
- [x] Scanner HTTP dùng thư viện chuẩn, URL allowlist, không cookie/auth/redirect, giới hạn kích thước/thời gian/tần suất và kiểm tra robots. Mặc định không gọi mạng; 403/429 dừng và có cooldown.
- [x] Parser thị trường kiểm tra sản phẩm, rarity, variant, giao hàng, rating, số seller/offer và giá; giá lịch sử, dữ liệu dán/HTTP và loại giao hàng không bị gộp chung.
- [x] Model AI và pip install không tự chạy. Chế độ mặc định dùng exact/lexical; embeddings bật riêng và có fallback.
- [x] CSV/JSON ghi hoàn chỉnh bằng file tạm; số tiền JSON là chuỗi Decimal chính xác; xử lý văn bản có thể thành công thức bảng tính.
- [x] File template đã tồn tại được giữ nguyên khi chạy lại. Mẫu shop có đủ 54 ID nhưng để trống giá/vốn.
- [x] Thêm README, requirements, runner và bộ kiểm thử đọc trực tiếp từ notebook bàn giao.
- [x] Người dùng báo đã Run All trên Kaggle và gửi ảnh ô kết quả cuối ngày 15/12/2026: 8 dòng giá, 2 nhóm sản phẩm/giao hàng, 1 dòng ghép supplier, 0 lỗi ở phần này. Phân biệt bằng chứng từ ảnh với kiểm tra tự động và với kết nối trực tiếp.

## Hoàn thành tiếp ở bản 1.8

- [x] Sửa parser GGsel nhận năm hiển thị sau rarity và giữ đúng tên/rating/giá khi HTML tách inline tag. Vẫn kiểm tra đúng item, variant, rarity, delivery và số offer; từ chối card trùng không có ID phân biệt.
- [x] CSV được kiểm tra header gốc, số trường mỗi bản ghi, UTF-8, kích thước, độ dài và số dòng trước khi tạo DataFrame. Giữ giá chính xác và ID dạng chuỗi; lỗi không lộ dòng dữ liệu hoặc đường dẫn riêng.
- [x] Thiếu/lỗi một CSV, lỗi ID shop hoặc input Discord không hợp lệ được ghi riêng; không chuyển sang dữ liệu demo và không chặn các mục scanner độc lập. Template tạo trước và giữ nguyên nội dung đã có.
- [x] `PRICING_CONFIG_CONFIRMED=False` mặc định. Real mode chưa xác nhận cấu hình chỉ hiển thị đầu vào; target/floor/profit/suggested để trống với `UNCONFIRMED_PRICING_POLICY`, không dùng phí mẫu làm phí thật.
- [x] Loại chính shop khỏi supplier ranking, minimum, channel comparison và what-if, kể cả khi caller cung cấp minimum trực tiếp. Giữ raw quote để xem lại.
- [x] Chặn Unicode surrogate không hợp lệ trước xuất CSV; tuổi báo giá/cấu hình giả định sai không làm dừng GGsel phía sau. Tiếng Việt và emoji hợp lệ được giữ nguyên.
- [x] Bảng cuối và `run_status.json` tách nguồn demo/sample/lịch sử/input/HTTP, lỗi từng mục và việc còn thiếu. Đây là tóm tắt dữ liệu hiện có trong phiên, không phải chứng nhận chạy mọi cell trong kernel mới hay giá live.

## File sửa/thêm

| File | Vai trò |
| --- | --- |
| `SellerHub-AI-v1.1.ipynb` | Toàn bộ ứng dụng notebook; không cần các fragment trong môi trường phát triển |
| `README.md` | Cách chạy Kaggle/local, cấu hình, dữ liệu vào và file đầu ra |
| `requirements.txt`, `requirements-dev.txt` | Phụ thuộc xử lý và kiểm chứng; không ép tải model AI |
| `scripts/run_notebook.py` | Thực thi toàn bộ cell và ghi báo cáo kiểm chứng |
| `tests/notebook_support.py` | Đọc source của chính notebook, output tách vào thư mục tạm |
| `tests/test_pricing.py` | 13 bài kiểm tra engine, config, nguồn, Decimal và xuất file |
| `tests/test_suppliers.py` | 25 bài kiểm tra parser, nguồn/thời điểm, alias và phép tính nhập thêm |
| `tests/test_scanners.py` | 17 bài kiểm tra parser, HTTP giả lập và giới hạn truy cập |
| `tests/test_notebook_workflow.py` | 14 bài kiểm tra CSV, template, input một phần, policy, xuất file và mặc định không tải model |
| `tests/test_run_status.py` | 8 bài end-to-end về trạng thái nguồn, input lỗi, Unicode, cấu hình tuổi/chi phí và các mục độc lập |
| `VALIDATION.json` | Kết quả kiểm chứng bản source hiện tại; giữ riêng bằng chứng Kaggle 1.7 do người dùng cung cấp |
| `.gitignore`, `HANDOFF.md` | Loại output/dữ liệu môi trường khỏi source, lưu trạng thái bàn giao |

## Kiểm tra thực tế

Môi trường: Python 3.12.16, pandas 2.2.3, IPython 9.19.1, nbformat 5.11.1.

| Kiểm tra | Kết quả |
| --- | --- |
| `python -m unittest discover -s tests` | **77/77 đạt**, không dùng override fragment; đọc chính `.ipynb` bàn giao |
| `python scripts/run_notebook.py --output-dir ./validation-output/v1.8-final --save-executed ./validation-output/v1.8-final/review.executed.ipynb` | **23/23 cell code thực thi bằng IPython**, không có lỗi; tạo 21 file CSV/JSON dữ liệu |
| Kiểm tra notebook schema/AST | Hợp lệ; đủ 33 ID cell duy nhất; source giao không kèm output cũ |
| `git diff --check` | Đạt |
| Luồng CSV `DEMO=False` bằng fixture | Đọc file → kiểm tra nguồn/giá → tính → xuất JSON chính xác; dữ liệu nguồn không bị đổi và URL có credential giả lập không xuất ra |
| File đầu ra mặc định | 48 set catalog; 54 dòng shop template; 67 dòng supplier mẫu; 65 nhóm giá supplier; 8 quote GGsel lịch sử; 4 dòng engine demo |
| Ảnh Kaggle của bản 1.7 do người dùng cung cấp sau khi báo Run All | Ô cuối hiển thị `Market rows: 8`, `products/delivery groups: 2`, `supplier joins: 1`, `errors: 0`; chưa đọc độc lập log toàn bộ cell hay kiểm tra hash source của phiên này |

Giá demo vẫn là giá thử. Ví dụ regression Harvester cho kết quả 799 RUB và lợi nhuận 139.10 RUB theo cấu hình mẫu; đây không phải khuyến nghị giá thật.

**Giới hạn kernel trong môi trường trợ lý:** đã thử Jupyter kernel riêng qua TCP và IPC, đều bị môi trường từ chối socket ZeroMQ với `Operation not permitted`. Không thay quyền hoặc vượt chặn. Runner có chế độ IPython cùng tiến trình, thực thi toàn bộ code thật mà không cần socket; đó là chế độ đã kiểm chứng tự động. Nhánh `--engine kernel` chưa được kiểm chứng tại đây.

**Bằng chứng Kaggle từ người dùng (bản 1.7):** ảnh cho thấy output ô cuối và nhánh `main`/file `SellerHub-AI-v1.1.ipynb` trong panel GitHub. Dữ liệu thị trường là `INDEXED_HISTORICAL_SNAPSHOT`; dòng so supplier dùng `SAMPLE` và `UNKNOWN_TIME`. Ảnh không chứng minh chạy lại toàn bộ cell trong kernel sạch, không xác nhận các file xuất ra, hash notebook hoặc HTTP/Discord trực tiếp. Không nâng trạng thái kết nối live từ ảnh. Ảnh của bản 1.7 không xác nhận bản 1.8 hiện tại đã chạy trên Kaggle.

## Phần còn cần dữ liệu/quyền thực tế

1. **Discord trực tiếp:** hiện đọc văn bản/JSON được cung cấp. Cần nguồn xuất hoặc connector được quản trị viên cho phép để đọc server tự động. Không nhập Discord user token, cookie hoặc mật khẩu vào notebook.
2. **GGsel HTTP/live:** logic đã được kiểm thử bằng transport giả lập. Lần thử đọc `https://ggsel.net/robots.txt` trực tiếp trong môi trường trợ lý trả `MarketFetchError: Cannot read the public page; stopped without retry.` Không gửi request tới trang sản phẩm sau lỗi này. Kết quả web search hiện là bản index/cache (Harvester: hai tuần trước; Elderwood Set: tuần trước), nên không dùng làm giá mới. Chưa xác minh HTTP/DOM hiện tại hoặc stock thật. Snapshot vẫn là lịch sử.
3. **Cấu hình kinh doanh:** cần phí, tỷ giá, vốn thật, các alias/thành phần set đã được xác minh. Giá và phí mặc định là minh họa.
4. **Embeddings:** default lexical đã chạy; chưa tải và kiểm chứng model embeddings trong môi trường này. Bật tùy chọn ở mục 3 khi có môi trường thích hợp.
5. **Ghi giá/đăng hàng/triển khai:** notebook không có những thao tác này. Không có sản phẩm hoặc giá thật nào bị thay đổi trong phiên làm việc.

## Tiếp tục từ đây

Dùng notebook 1.8 trên `main`, giữ tên file `SellerHub-AI-v1.1.ipynb`. Người dùng đã báo chạy Run All và cung cấp ảnh output của bản 1.7; bản 1.8 đã qua kiểm chứng local nêu trên và cần pull về nếu muốn dùng trên Kaggle. Bước tiếp theo là dùng hai template và cấu hình dữ liệu thật, không cần yêu cầu chạy lại bản cũ chỉ để xác nhận ảnh này. Khi có cấu hình thực tế, đặt `PRICING_CONFIG_CONFIRMED=True`; trước đó giữ giá đề xuất trống. Cần báo giá mới có nguồn/thời điểm, giá bán/vốn thật, phí và tỷ giá thực tế. Chỉ có thể xác minh các connector/live ở trên khi có nguồn và quyền phù hợp; không cần lặp lại việc kiểm tra source đã hoàn thành.

Các sửa đổi thử nghiệm trong checkout ứng dụng `thuan222/sellerhub` trước khi người dùng chỉ định repo được giữ riêng, chưa gửi lên GitHub và không thuộc bản bàn giao notebook này. Kết quả test của ứng dụng đó không được tính vào các con số trên.
