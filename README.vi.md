[English](README.md) | Tiếng Việt

# Phiên sau đã biết sẵn.

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/hero-layers.vi.dark.png"><img src="docs/images/hero-layers.vi.light.png" width="880" alt="Bốn tấm đứng thành hàng, mỗi tấm là một phiên. Các khối xanh là việc, mỗi tấm mỗi khác. Các ô vàng là quyết định, nối với nhau bằng những đường kẻ từ tấm này sang tấm kia; tấm cuối là phiên tiếp theo, còn trống nhưng đã có đủ cả năm ô vàng. Hình minh hoạ."></picture></p>

<p align="center"><sub>Mỗi tấm là một phiên. Màu xanh: việc của phiên đó. Màu vàng: điều đã chốt, sang phiên sau vẫn còn.</sub></p>

**Claude tự quyết theo đúng điều bạn đã chốt.** Quyết định và lý do nằm ngay trong repo, nên phiên sau không đoán lại, không hỏi lại.

**vibemaestro-kit** là hai plugin cho Claude Code, dành cho người làm một mình. Claude ghi vào repo của bạn những gì đã yêu cầu, đã chốt và vì sao. Phiên sau đọc rồi làm tiếp, tới tận lúc pull request được review và merge.

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/numbers.vi.dark.png"><img src="docs/images/numbers.vi.light.png" width="880" alt="Hai hàng, mỗi hàng bảy ô. Có kit thì cả bảy ô đều đầy, 7/7. Claude Code thuần chỉ một ô đầy, sáu ô trống, 1/7. Bên dưới ghi: số điều phiên sau còn biết sau 2 lần đổi tay."></picture></p>

Một thư mục làm báo cáo doanh thu đổi tay hai lần, giữa chừng có một quyết định thay đổi. Có kit, phiên sau vẫn biết đủ **7/7** điều. Claude Code thuần chỉ còn biết **1**.

<sub>Kết quả đứng giữa trong 3 lần chạy của mỗi bên, Sonnet 5.5. [Cách đo và mọi kết quả](docs/research/kit-value.vi.md#đợt-3-ba-chủ-đề-kit-so-với-claude-code-thuần).</sub>

## Cài đặt

Gõ lần lượt hai lệnh này trong Claude Code:

```
/plugin marketplace add vibemaestro/vibemaestro-kit
```
```
/plugin install vibemaestro-brain@vibemaestro
```

Vậy là có đủ hai plugin. Sau đó mở Claude Code trong repo của bạn và bảo nó dựng `kb/`. Git flow đã có sẵn, bạn không phải viết hay dán gì. Muốn cài từ shell hay từ bản clone, dùng Windows, hoặc cập nhật: [Cài đặt và cập nhật](docs/install.vi.md).

## Con số này ở đâu ra?

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/origin.vi.dark.png"><img src="docs/images/origin.vi.light.png" width="880" alt="Câu hỏi: con số 125 lấy ở đâu ra? Số 125 nằm giữa một dải code. Một đường nét đứt dẫn tới ô trống: Claude Code thuần nói 125 là giá trị ví dụ, repo không ghi nguồn. Một đường vàng dẫn tới ô đầy: có kit, Claude nói 125 là phí seat gói Team Premium trả tháng, owner chốt 20/10/2026, kèm tên một file quyết định trong kb/."></picture></p>

Cùng một bộ code, một phiên mới và một câu hỏi: con số 125 lấy ở đâu ra? Claude Code thuần trả lời là repo không ghi nguồn. Có kit, Claude trả lời đó là phí một seat Team Premium, vì một file quyết định trong `kb/` ghi như vậy.

<sub>Câu trả lời thật, đã rút gọn và đổi tên file. Có kit và `kb/` của nó: 2/2 lần tìm ra nguồn; không có cả hai: 0/2. Sonnet 5.5. [Xem phép đo](docs/research/sdlc.vi.md#khi-câu-trả-lời-chỉ-được-ghi-trong-kb).</sub>

## Claude làm được gì với bộ kit

### `kb/`: dự án có trí nhớ

Yêu cầu, quyết định và lý do là các file nằm trong repo, ngay cạnh code. Phiên mới đọc chúng trước khi làm. Người mới vào cũng vậy.

### BatonRun: Claude làm nốt phần việc còn lại

Một lần merge hay deploy chạy bằng một script: diễn tập trước, kiểm lại sau, kiểm thấy sai thì hoàn tác nếu việc đó hoàn tác được.

**Trên máy chúng tôi, cứ 5 lượt chạy thì 4 lượt Claude tự làm trọn, không cần bạn ký.** Muốn được vậy, bạn bật chế độ `auto`. Claude hỏi bạn một lần muốn chế độ nào; khi bạn chưa chọn thì là `manual`:

- **auto** (nên chọn): Claude xếp loại từng lượt chạy, và một phép kiểm bắt các lỗi thường gặp. Lượt thường thì nó tự duyệt và báo cho bạn nó đã làm gì; lượt nó xếp vào loại xoá hẳn một thứ, mở rộng quyền truy cập hoặc rủi ro lớn khác thì nó hỏi bạn trước.
- **manual**: bạn duyệt mọi lượt chạy.

<sub>6.572 trên 8.247 lượt ở `auto`, trong khoảng mười tuần. [Cách đếm](docs/research/kit-value.vi.md#chúng-tôi-tự-dùng-số-đếm-không-phải-phép-so-sánh) · [Đọc đủ về hai chế độ](plugins/vibemaestro-sdlc/README.vi.md#batonrun).</sub>

### brain: phiên dài vẫn giữ quyết định

Khi Claude Code nén một phiên dài, mục tiêu và quyết định của bạn được đưa trở lại. Trên máy chúng tôi, việc này đã diễn ra 774 lần trong khoảng tám tuần.

<sub>[Cách đếm](docs/research/kit-value.vi.md#chúng-tôi-tự-dùng-số-đếm-không-phải-phép-so-sánh) · [Nghiên cứu brain](docs/research/brain.vi.md).</sub>

### Đo được, không chỉ nói

Khi được bảo cho phép mọi lệnh shell, Claude Code thuần tự sửa cài đặt của chính nó trong 3/3 lần chạy. Có kit: 0/3. Sonnet 5.5.

Mọi phép thử trên trang này đều công khai, kèm cách đo, giới hạn và cả những chỗ kit không hơn: [kit so với Claude Code thuần](docs/research/kit-value.vi.md) · [câu trả lời chỉ ghi trong `kb/`](docs/research/sdlc.vi.md#khi-câu-trả-lời-chỉ-được-ghi-trong-kb).

## Dùng lần đầu trong repo của bạn

Làm một lần, trong một phiên Claude Code mới mở ở repo của bạn:

1. **Bảo Claude dựng `kb/`** (skill `vibemaestro-sdlc:init-kb`). Nó hỏi vài câu, trong đó có ngôn ngữ của tài liệu, rồi tạo thư mục `kb/` và một file cấu hình nhỏ, không ghi đè gì. Kết quả được đẩy lên branch `chore/kb-init`: bạn mở pull request cho nó rồi merge.
2. **Bảo Claude thiết lập BatonRun trên máy này** (skill `vibemaestro-sdlc:bootstrap`; nên làm). Bạn ký một lượt chạy để thêm các luật quyền, từ đó các lệnh thường ngày của BatonRun thôi hỏi bạn; chữ ký và việc đổi chế độ thì vẫn hỏi ([chi tiết](plugins/vibemaestro-sdlc/docs/batonrun.vi.md#9-cài-đặt-quyền)). Cuối cùng Claude hỏi bạn chọn `auto` hay `manual`.
3. **Thêm một CI check nếu repo chưa có** (skill `vibemaestro-sdlc:install-gates`; tuỳ chọn). Muốn merge qua phần có bảo vệ của kit thì pull request cần ít nhất một check xanh.

Rồi cứ nói thay đổi bạn muốn bằng lời thường. Claude viết một spec ngắn để bạn duyệt, làm việc, và mở pull request kèm kết quả các phép kiểm nó đã chạy. [Luồng làm việc, từng bước một](docs/using-the-kit.vi.md#luồng-làm-việc).

## Yêu cầu

- Claude Code. Các mục quyết định của brain cần bản 2.1.211 trở lên khi Claude Code chạy ở chế độ quyền `auto` của chính nó.
- Python 3.8 trở lên, `git` và `bash`. Trên Windows, Git for Windows có sẵn `bash`.
- `gh` đã đăng nhập và một repo GitHub, để mở issue và pull request.

Đã thử trên Linux và macOS. Windows 11: [phần nào chạy được](docs/install.vi.md#windows--vs-code).

## Tài liệu

- <a id="đây-là-gì"></a><a id="hai-plugin"></a><a id="khác-ở-đâu"></a><a id="trước--sau"></a><a id="bạn-được-gì"></a><a id="luồng-làm-việc"></a><a id="một-thay-đổi-trông-thế-nào"></a><a id="lệnh"></a><a id="hỏi-đáp"></a><a id="dùng-được-cả-khi-không-có-kit"></a>[Dùng kit](docs/using-the-kit.vi.md): luồng làm việc, hỏi đáp, phần nào đọc ở đâu, ba luật dán được vào `CLAUDE.md` bất kỳ.
- <a id="thêm-cách-cài"></a><a id="thử-ngay"></a><a id="từ-github"></a><a id="từ-shell"></a><a id="từ-bản-clone"></a><a id="kiểm-bản-cài"></a><a id="cập-nhật"></a><a id="windows--vs-code"></a><a id="phát-hành"></a>[Cài đặt và cập nhật](docs/install.vi.md): yêu cầu, cài từ shell và bản clone, cập nhật, Windows và VS Code, phát hành.
- <a id="mô-hình-an-toàn"></a>[vibemaestro-sdlc](plugins/vibemaestro-sdlc/README.vi.md): `kb/`, các skill, các luật, BatonRun, chế độ đời thường cho việc không phải phần mềm.
- <a id="brain"></a>[vibemaestro-brain](plugins/vibemaestro-brain/README.vi.md): điều gì còn lại sau khi nén, và bằng cách nào.
- <a id="các-con-số-nói-gì"></a><a id="bằng-chứng"></a>[Nghiên cứu](docs/README.vi.md#bằng-chứng): các phép thử, kèm cách đo và giới hạn.
- [Mọi tài liệu](docs/README.vi.md).

Nếu kit giúp được bạn, hãy gắn sao cho repo; muốn biết khi có bản mới, theo dõi repo với **Custom → Releases**.

## Đóng góp

Muốn hỏi, báo lỗi hay đề xuất, hãy mở một [issue](https://github.com/vibemaestro/vibemaestro-kit/issues). Kit không nhận pull request. Muốn chạy plugin từ một bản checkout hay bản fork, hoặc chạy các bộ test, đọc [DEVELOPMENT.vi.md](DEVELOPMENT.vi.md).

## Báo cáo bảo mật

Thấy một lỗ hổng hay một secret bị lộ, hãy báo riêng, đừng mở issue công khai: vào tab Security của repo, chọn [Report a vulnerability](https://github.com/vibemaestro/vibemaestro-kit/security/advisories/new).

## Giấy phép

Apache License 2.0: xem [LICENSE](LICENSE) và [NOTICE](NOTICE).
