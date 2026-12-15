# SellerHub-AI-v1 · MM2 Pricing Lab 1.8

Notebook đối chiếu báo giá MM2 từ Discord, GGsel và giá vốn shop. File chính là **`SellerHub-AI-v1.1.ipynb`**; giữ tên file để dễ cập nhật notebook đang dùng trên Kaggle.

Notebook xử lý dữ liệu và xuất báo cáo **chỉ xem trước**. Không có endpoint đổi giá, đăng sản phẩm hay gửi tin nhắn. Dữ liệu mẫu, snapshot lịch sử và nội dung người dùng nhập có nhãn riêng; không được coi là bằng chứng kết nối trực tiếp.

## Chạy trên Kaggle

1. Tải `SellerHub-AI-v1.1.ipynb` từ nhánh chứa bản cập nhật này.
2. Import vào Kaggle, chọn Python và CPU. Bản mặc định không cần GPU, không tự cài package hoặc tải model.
3. Giữ `DEMO=True` cho lần kiểm tra đầu, rồi chọn **Run All**.
4. Xem bảng **Tóm tắt kết quả** ở cuối notebook và các file ở `/kaggle/working/sellerhub_ai`. `run_status.json` ghi nguồn dữ liệu, lỗi từng phần và bước còn thiếu; số lỗi seller không phải số lỗi của toàn notebook.

Tên shop đã cấu hình là **TheFlash247** để loại shop mình khỏi đối thủ. Danh mục có 83 mã, gồm 48 set lịch sử, 6 mã ban đầu và 29 mã đã đối chiếu từ tin Discord. Báo cáo giữ giá danh mục lịch sử riêng khỏi giá vốn và giá thị trường hiện tại.

## Nhập dữ liệu của bạn

### Vốn, giá bán và báo giá

Lần chạy đầu tạo `offers_template.csv` và `shop_template.csv`. Mẫu shop mới liệt kê 83 mã với giá và vốn để trống. File mẫu đã có tiếp tục giữ dữ liệu bạn điền. Mã từ tin Discord có trong cột `candidate_id` của `discord_supplier_preview.csv`.

| Cột trong offers | Nội dung cần điền |
| --- | --- |
| `source` | `discord` hoặc `ggsel` |
| `item_id` | ID đã kiểm tra đúng món, Normal/Chroma và thành phần set |
| `title`, `seller` | Tên món và người bán thực tế |
| `price`, `currency` | Giá đúng một đơn vị bán; tiền tệ có tỷ giá đã kiểm tra |
| `quantity` | `1`; số đơn vị trong giá đang so, không phải toàn bộ stock supplier |
| `in_stock`, `side` | `true` sau khi kiểm tra còn hàng; `WTS` hoặc `SELL` |
| `observed_at` | Thời điểm kiểm tra thực tế, ISO 8601 có múi giờ, ví dụ `2026-12-15T10:00:00+07:00` |
| `url` | Link tin nhắn Discord hoặc trang sản phẩm MM2 GGsel HTTPS, không chứa key/token |

Trong mẫu shop, điền `current_price_rub` và **`inventory_cost_rub` thực tế** theo ID. Không thay vốn hàng đang có bằng giá supplier mới chào. Phiên bản này yêu cầu mỗi ID chỉ có một dòng shop.

Upload hai CSV vào dữ liệu riêng của notebook, rồi sửa ô cấu hình đầu:

```python
DEMO = False
OFFERS_CSV = '/kaggle/input/private-data/offers.csv'
SHOP_CSV = '/kaggle/input/private-data/shop.csv'
# Chỉ đặt True sau khi đã điền/kiểm tra phí, FX và các tham số bên dưới cho shop.
PRICING_CONFIG_CONFIRMED = True
```

Điền phí và tỷ giá thực tế ở `FEE`, `FIXED_FEE`, `MIN_PROFIT`, `TICK`, `MAX_CHANGE_PCT`, `FX_TO_RUB`. `FEE` dùng tỷ lệ, ví dụ `Decimal('0.10')` nghĩa là 10%. Các giá trị mặc định là cấu hình thử nghiệm, không khẳng định mức phí tài khoản. Với set, chỉ thêm ID vào `VERIFIED_SET_IDS` sau khi kiểm tra thành phần.

`PRICING_CONFIG_CONFIRMED` mặc định **False**. Trong chế độ dữ liệu thật, nếu chưa xác nhận cấu hình, bảng vẫn hiển thị dữ liệu đầu vào với trạng thái `UNCONFIRMED_PRICING_POLICY`; giá mục tiêu, giá sàn, lợi nhuận và giá đề xuất để trống. Phí mẫu 10% không tự trở thành phí thực tế khi đổi `DEMO=False`. Đây là xác nhận dữ liệu tính toán, không cấp quyền gửi giá lên sàn.

CSV dùng UTF-8 (chấp nhận BOM), dấu phẩy và header duy nhất. Header trùng, thiếu cột, dòng thừa/thiếu trường hoặc dữ liệu vượt giới hạn sẽ có lỗi rõ ràng, không bị pandas tự đổi tên cột rồi bỏ qua. File bị lỗi giữ nguyên; mục nhập lỗi dùng bảng rỗng đúng schema, ghi vào `INPUT_ISSUES` và không nạp dữ liệu demo thay thế. Các mục supplier/GGsel độc lập vẫn tiếp tục chạy. Trường hợp engine không nhận được ID shop hợp lệ cũng được ghi lỗi riêng, không xuất đề xuất giá.

Engine kiểm tra cấu hình, giá, tiền tệ, nguồn, thời điểm, stock và ID. Báo giá không phù hợp được xuất kèm lý do loại bỏ. Thiếu vốn, thiếu giá hiện tại, giá dưới sàn lợi nhuận hoặc biến động vượt giới hạn đều chặn đề xuất. Số tiền dùng `Decimal`; JSON xuất tiền dạng chuỗi thập phân để giữ giá trị chính xác.

### Tin supplier Discord

Ở mục Discord Supplier Scanner, điền `DISCORD_MESSAGES` hoặc đường dẫn JSON theo mẫu có sẵn. Nhận tin Selling/WTS, stock `2x`, USD trước/sau số và đơn giá `/1` hoặc `each`. Giá thiếu đơn vị phải được xác nhận theo đúng tin hoặc nguồn đã cấu hình.

Mẫu nhập ngày 15/12/2026 có 57 báo giá và đã xử lý 31 mục nhận diện còn lại bằng 29 mã danh mục. Mortal Set là bộ Mortal và Immortal theo danh mục, còn thành phần bộ Boxer rao vẫn cần xác nhận. Ba dòng của Gabriel giữ bằng chứng ảnh và cả 57 dòng có `stock_verified=False`.

Parser giữ riêng Normal/Chroma, set/item, người bán và nguồn. Giá mẫu không nhập chung với dữ liệu mới. Báo giá không rõ thời điểm, đã cũ hoặc ở tương lai có nhóm riêng; tên giống hoặc giá rẻ không chứng minh còn hàng. Không cộng stock của nhiều tin như thể đó là các kho độc lập. Báo giá mang tên shop mình `TheFlash247` bị loại khỏi ranking, minimum, so sánh kênh và tính nhập thêm, nhưng vẫn giữ trong bảng dữ liệu gốc để xem lại. Alias chưa xác minh chỉ tạo câu hỏi/ứng viên để kiểm tra.

Nếu đường dẫn/JSON, Unicode hoặc batch tin Discord không hợp lệ, mục này ghi lỗi vào `discord_skipped.csv` và `run_status.json`, không chuyển sang mẫu và vẫn cho mục GGsel tiếp tục. Parser giữ nguyên kiểm tra nguồn; lỗi batch không được biến thành báo giá hợp lệ. Cấu hình tuổi báo giá hoặc giả định chi phí sai được ghi thành lỗi riêng để mục GGsel phía sau tiếp tục.

### Dữ liệu GGsel

- **Catalog preview:** dán nội dung trang hoặc chọn file UTF-8; giá catalog chưa phải báo giá đối thủ đã xác minh.
- **Seller detail pilot:** hai URL sẵn có — Harvester và Elderwood Set; kiểm tra tên, variant, rarity, số seller/offer, giá RUB, kiểu giao hàng và nguồn.
- Snapshot có sẵn là dữ liệu chỉ mục lịch sử, không có thời điểm quan sát giá thực tế. Nó được giữ riêng và không tự đi vào engine giá thật.
- Parser nhận năm hiển thị tùy chọn sau thuộc tính (ví dụ `2021`), giữ đúng chữ/số khi HTML chia thành nhiều inline tag, và từ chối card trùng không có offer ID để phân biệt. Năm hiển thị không phải thời điểm quan sát giá. Reader xử lý HTML tĩnh; không dựng nội dung bằng JavaScript.
- HTTP mặc định tắt. Chỉ bật `GGSEL_ALLOW_FETCH` hoặc `GGSEL_DETAIL_FETCH_AUTHORIZED` sau khi xác nhận quyền truy cập tự động. Reader dùng HTTP trực tiếp, không mở tab Chrome, không gửi cookie/key, không theo redirect, có giới hạn tải và thời gian chờ. Gặp chính sách hoặc phản hồi không phù hợp thì dừng.

## Ghép tên bằng AI

Ghép chính xác và lexical chạy ngay trong chế độ mặc định. Nếu muốn embeddings, tại mục 3 đặt `ENABLE_AI_MATCHING=True`. Chỉ đặt `INSTALL_AI_DEPENDENCIES=True` khi cần cài thư viện tùy chọn. Lần đầu model có thể cần tải qua mạng.

Nếu model không dùng được, notebook báo rõ và dùng lexical fallback. Kết quả luôn là `REVIEW_REQUIRED`; bộ lọc giữ riêng Chroma, Set và Full Set.

## File kết quả

| Nhóm | Mục đích |
| --- | --- |
| `run_status.json` | Tóm tắt dữ liệu hiện có trong phiên, lỗi từng phần, việc còn thiếu; không phải chứng nhận chạy toàn bộ kernel hay kết nối live |
| `mm2_sets_catalog.csv`, `*_template.csv` | Tra ID và nhập dữ liệu thực tế |
| `demo_pricing.*` / `dry_run_pricing.*`, `*_rejected.csv` | Kết quả engine và dòng bị loại; xem `status`, `data_scope`, `mode`, `write_enabled` |
| `ai_match_candidates.csv` | Ứng viên ghép tên |
| Các file `discord_*` | Báo giá supplier, câu hỏi và dữ liệu bị bỏ qua |
| Các file `ggsel_*`, `supplier_*` | Dữ liệu thị trường và tính toán nhập thêm, có nhãn nguồn |

Báo cáo được ghi nguyên vẹn bằng file tạm rồi thay thế. Văn bản seller/title được xử lý để tránh thành công thức khi mở CSV trong bảng tính. File nguồn của bạn không bị sửa. Báo cáo được tính lại mỗi lần chạy; template đã tồn tại được giữ nguyên.

## Chạy và kiểm tra trên máy

Dùng Python 3.12, phiên bản đã kiểm chứng trong phiên làm việc này:

```sh
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
python scripts/run_notebook.py
```

Runner mặc định thực thi tuần tự toàn bộ cell bằng IPython trong cùng tiến trình, giữ output bảng và dừng khi có cell lỗi. Kết quả ghi tại `validation-output/run-summary.json`, có tên chế độ kiểm chứng rõ ràng. Có thể lưu riêng notebook đã chạy:

```sh
python scripts/run_notebook.py --output-dir ./validation-output --save-executed ./validation-output/review.executed.ipynb
```

Nếu môi trường cho phép khởi chạy Jupyter kernel riêng, dùng `python scripts/run_notebook.py --engine kernel`. Trong môi trường kiểm tra của trợ lý, socket ZeroMQ cho kernel riêng bị hệ thống từ chối cả TCP lẫn IPC; vì vậy kết quả kiểm tra tự động tại đây là thực thi 23 cell bằng IPython, chưa phải chạy bằng kernel Jupyter tách riêng. Kết quả người dùng chạy trên Kaggle được ghi riêng bên dưới.

Unit test đọc trực tiếp cell trong notebook bàn giao. Không có bản logic mô phỏng riêng dùng thay việc kiểm tra notebook.

## Trạng thái thực tế

Ngày 15/12/2026, ở bản 1.7, người dùng báo đã chọn **Run All** trên Kaggle và gửi ảnh ô kết quả cuối: `Market rows: 8 | products/delivery groups: 2 | supplier joins: 1 | errors: 0`. Ảnh xác nhận ô cuối đã có output; chưa kiểm tra độc lập log của toàn bộ cell, phiên kernel mới hoặc hash source trong Kaggle. Giá thị trường trong ảnh có nhãn `INDEXED_HISTORICAL_SNAPSHOT`, supplier có nhãn `SAMPLE` và `UNKNOWN_TIME`; đây chưa phải kiểm chứng lấy giá trực tiếp. Bằng chứng này không tự xác nhận bản 1.8 đã chạy trên Kaggle. Bước tiếp theo là điền dữ liệu, phí, tỷ giá và vốn thực tế theo mục **Nhập dữ liệu của bạn**.

Xem [HANDOFF.md](HANDOFF.md) để biết kiểm tra đã chạy và các phần cần dữ liệu/quyền. Chạy thành công bằng fixture hoặc dữ liệu mẫu xác nhận hành vi code; không xác nhận quyền Discord, phiên GGsel hay giá/stock ngoài thị trường.
