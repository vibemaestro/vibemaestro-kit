<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/name.dark.png"><img src="docs/images/name.light.png" width="270" alt="vibemaestro-kit"></picture></p>

<h1 align="center"><a id="vibe-code-ngày-qua-ngày-chất-lượng-vẫn-giữ"></a>Vibe code ngày qua ngày, chất lượng vẫn giữ.</h1>

<p align="center">Second brain và quy trình SDLC cho Claude Code.</p>

<p align="center"><a href="https://github.com/vibemaestro/vibemaestro-kit/releases"><img src="https://img.shields.io/badge/dynamic/json?style=flat-square&amp;labelColor=0b1526&amp;url=https%3A%2F%2Fraw.githubusercontent.com%2Fvibemaestro%2Fvibemaestro-kit%2Fmain%2Fplugins%2Fvibemaestro-sdlc%2F.claude-plugin%2Fplugin.json&amp;query=%24.version&amp;prefix=v&amp;label=release&amp;color=24507f" alt="release"></a> <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-24507f?style=flat-square&amp;labelColor=0b1526" alt="license: Apache-2.0"></a> <a href="#cài-đặt"><img src="https://img.shields.io/badge/Claude%20Code-plugin-24507f?style=flat-square&amp;labelColor=0b1526" alt="Claude Code plugin"></a></p>

<p align="center"><sub><a href="README.md">English</a> · Tiếng Việt</sub></p>

<p align="center"><img src="docs/images/hero.vi.png" width="880" alt="Phía trên là second brain, một mạng nút hình bộ não, ở giữa là ô mục tiêu sáng màu vàng. Ánh sáng từ đó đi xuống Phiên 1, 2, 3 và Phiên tiếp theo; tấm nào cũng mang cùng ô mục tiêu ấy. Dưới chân bốn phiên là một con đường chung: Yêu cầu, Spec, Code, Review, một cổng kiểm tra, rồi Merge. Tất cả đứng trên BatonRun, một khối script: hai bước đã xong, bước thứ ba lỗi, bước thứ tư chưa chạy, và một đường đưa cả chuỗi về điểm đầu. Hình minh hoạ."></p>

<p align="center"><b>vibemaestro-kit</b> gồm hai plugin, dành cho người làm một mình.</p>

## Vibe code vài tiếng thì vui, vài tuần thì bắt đầu đau

Lúc đầu mọi thứ chạy rất nhanh. Rồi dự án lớn dần, các phiên nối nhau, và có thể bạn đã nghe chính mình nói một trong những câu này:

**“Hôm qua chốt rồi mà?”**<br>
Mở phiên mới, Claude hỏi lại từ đầu, hoặc làm ngược điều bạn đã chốt. [Second brain](#second-brain) đưa mục tiêu và quyết định của bạn trở lại khi một phiên bắt đầu.

**“Con số này ở đâu ra?”**<br>
Code vẫn chạy, nhưng không còn ai nhớ vì sao nó như vậy. [Quy trình SDLC](#kb) giữ quyết định và lý do trong `kb/`, ngay cạnh code, nên Claude tra lại được.

**“Nó bảo xong rồi mà.”**<br>
Bạn mở ra thì lỗi, thế là lại tự tay kiểm tra từng thứ. [Quy trình SDLC](#sdlc) cho một agent với ngữ cảnh mới review bản cuối, rồi cổng kiểm tra chặn pull request chưa đạt.

**“Chạy được nửa thì hỏng.”**<br>
Để máy chạy qua đêm, sáng ra việc dở dang, chẳng biết thứ gì đã bị đổi. [BatonRun](#batonrun) chạy cả việc như một transaction: diễn tập trước, thấy sai thì hoàn tác nếu việc đó hoàn tác được.

## <a id="second-brain"></a><a id="brain-hôm-nào-cũng-nhắm-đúng-mục-tiêu"></a>Second brain: bạn chốt một lần, phiên sau vẫn thấy

Một việc kéo dài nhiều ngày đi qua nhiều phiên, và một phiên dài rồi cũng bị nén: Claude Code thay cuộc hội thoại bằng một bản tóm tắt, nên điều bạn chỉ nói một câu có thể rơi mất. Second brain giữ điều đó ở nơi không phụ thuộc vào bản tóm tắt. Bạn chốt mục tiêu và quyết định, còn Claude ghi việc đang làm, bước tiếp theo và bẫy cần tránh. Cả hai phần trở lại khi một phiên bắt đầu và sau khi phiên bị nén; trên máy chúng tôi, trong khoảng tám tuần, brain đã đưa chúng trở lại sau **774** lần nén. Hình dưới là một ví dụ.

<p align="center"><img src="docs/images/second-brain.vi.png" width="880" alt="Một bộ não bằng mạng nút, ở giữa là ô mục tiêu sáng màu vàng, nối xuống hai bảng. Bảng Bạn chốt: mục tiêu là khách tự đặt lịch; xong khi đặt xong trong 3 bước; không làm app riêng; xem lại sau 12 ngày; quyết định là giá luôn gồm thuế. Bảng Claude ghi: đang làm trang chọn giờ; tiếp theo là email xác nhận; cần tránh lưu giờ máy khách. Nội dung là ví dụ."></p>

- **Lời của bạn được giữ nguyên văn.** Mỗi mục tiêu còn ghi rõ thế nào là “xong”, điều gì sẽ không làm và ngày xem lại.
- **Chỉ bạn đổi được phần bạn chốt.** Mục tiêu và quyết định đã ghim chỉ thay đổi khi bạn đồng ý trong hộp thoại của Claude Code.

Đọc thêm: [cách brain hoạt động](plugins/vibemaestro-brain/README.vi.md#cách-hoạt-động) và [cách đếm 774 lần](docs/research/kit-value.vi.md#chúng-tôi-tự-dùng-số-đếm-không-phải-phép-so-sánh).

## <a id="sdlc"></a><a id="quy-trình-và-cổng-kiểm-tra-pull-request-nào-cũng-qua-cùng-một-chuẩn"></a>Quy trình SDLC: có spec trước khi code, có cổng trước khi merge

Khi Claude nói “xong rồi”, bạn cần biết việc đó đã đi qua những bước nào. Với kit, Claude ghi nguyên văn yêu cầu của bạn, viết một spec ngắn để bạn duyệt, rồi mới sửa code. Nó mở pull request kèm kết quả thật của các phép kiểm tra, và một agent với ngữ cảnh mới review bản cuối. Trước khi merge còn có cổng kiểm tra: trong hình dưới, một commit mới chưa được review, nên pull request dừng lại ở cổng. `pr-sensitive` đọc phần mô tả, comment và commit message của pull request, không đọc code.

<p align="center"><img src="docs/images/sdlc-gate.vi.png" width="880" alt="Một con đường đi qua Yêu cầu, Spec, Code, Review, một cổng kiểm tra, rồi tới Merge. Yêu cầu được ghi vào kb/intent, spec vào kb/specs, điều đã chốt vào kb/decisions. Ở cổng, pr-sensitive đạt vì phần mô tả, comment và commit message không lộ secret, pr-evidence báo đỏ vì commit mới chưa được review, nên pull request dừng ở đó và chưa tới Merge."></p>

- **Cổng cài một lần cho mỗi repo.** Đó là các CI check trên GitHub, và bạn chỉ cần bảo Claude cài (skill `install-gates`).
- **Pull request không nới được cổng bằng cách sửa cấu hình.** Lý do là cổng đọc cấu hình từ nhánh base. Khi còn check đỏ, đường merge có bảo vệ của kit từ chối pull request đó.
- **Ba agent, mỗi agent một việc.** `researcher` trả lời một câu hỏi từ code, tài liệu và web, ý nào cũng kèm nguồn. `design-reviewer` mở web app của bạn bằng Playwright có sẵn trong repo và đo những màn hình mà thay đổi chạm tới. `blind-grader` chấm các phiên bản của một thứ do AI làm ra mà không biết bản nào là bản nào.
- **Worktree cũ tự dọn.** Claude làm mỗi thay đổi trong một thư mục riêng. Khi việc đã merge, trong thư mục không còn gì dở dang và 24 giờ không ai dùng, kit xoá thư mục đó ở chế độ nền; còn nghi ngờ thì giữ lại, và branch thì luôn còn. Trên Windows kit không xoá gì.

Đọc thêm: [luồng làm việc, từng bước một](docs/using-the-kit.vi.md#luồng-làm-việc) và [từng cổng kiểm tra những gì](plugins/vibemaestro-sdlc/README.vi.md#cổng-gate).

### <a id="kb"></a>`kb/`: không cần đoán, câu trả lời có nguồn

Vài tuần sau, bạn gặp một con số trong code và không nhớ vì sao nó ở đó. Quy trình ở trên đã để lại yêu cầu, quyết định và lý do thành các file trong `kb/`, ngay cạnh code, nên phiên mới có chỗ để tra. Chúng tôi hỏi cùng một câu trên cùng một bộ code, với Sonnet 5.5. Khi có kit và `kb/` của nó, Claude tìm ra nguồn của con số trong **2/2** lần; khi không có cả hai thì **0/2**. Trong hình dưới, câu trả lời là thật, còn dòng code là ví dụ.

<p align="center"><img src="docs/images/kb-decision.vi.png" width="880" alt="Một dòng code ví dụ: seat_price = 125. Từ số 125, một đường vàng dẫn tới file kb/decisions/seat-price.md. Có kit, 2/2: 125 là phí seat gói Team Premium trả tháng, owner chốt 20/10/2026. Claude Code thuần, 0/2: 125 là giá trị ví dụ, repo không ghi nguồn. Câu trả lời thật, đã rút gọn và đổi tên file."></p>

Điều đã chốt cũng đi được qua những lần đổi tay. Trong một phép thử khác, một thư mục làm báo cáo doanh thu, không phải repo code, đổi tay hai lần và có một quyết định thay đổi giữa chừng. Có kit, phiên sau vẫn biết đủ **7/7** điều; Claude Code thuần chỉ còn biết **1/7**. Đó là kết quả đứng giữa trong 3 lần chạy của mỗi bên, ở chế độ đời thường, cũng với Sonnet 5.5.

Đọc thêm: [phép đo với con số 125](docs/research/sdlc.vi.md#khi-câu-trả-lời-chỉ-được-ghi-trong-kb) và [phép thử đổi tay, kèm mọi kết quả](docs/research/kit-value.vi.md#đợt-3-ba-chủ-đề-kit-so-với-claude-code-thuần).

## <a id="batonrun"></a><a id="batonrun-giống-như-transaction-nhưng-cho-script"></a>BatonRun: hỏng ở bước 3, về lại như lúc đầu

Có những việc gồm nhiều bước nối nhau: sửa vài file, đổi cơ sở dữ liệu, rồi ghi lại thay đổi. Nếu một bước hỏng giữa chừng, việc có thể nằm lại dở dang, và làm tiếp từ đó dễ sinh thêm lỗi. BatonRun gom cả việc vào một script và chạy nó như một transaction: diễn tập trước khi ghi bất cứ thứ gì, chạy thật, kiểm tra lại, và nếu hỏng thì hoàn tác những gì đã ghi. Hình dưới là một lượt chạy trên repo mẫu: bước thứ ba báo lỗi, và hai file đã sửa trở về như cũ.

<p align="center"><img src="docs/images/batonrun-undo.vi.png" width="880" alt="Lời in ra của một lượt BatonRun trên repo mẫu: sửa xong config/pricing.json và web/pricing.md, bước migrate db/014_price.sql báo lỗi no such table: plans, rồi phần undo khôi phục hai file đã sửa và in VERDICT undo ok. Một đường vàng đi từ bước lỗi, qua hai lần khôi phục, về điểm đầu."></p>

- **Không phải việc gì cũng rút lại được.** Việc như một lần merge được khai rõ trong script từ trước, và BatonRun báo cho bạn nếu nó không hoàn tác được.
- **File bị xoá thì vào thùng rác.** Script BatonRun của Claude chuyển file hay thư mục của bạn vào thùng rác thay vì chạy `rm`. Kit giữ nó ở đó 14 ngày, trừ khi máy của bạn dọn thùng rác sớm hơn, và Claude đưa lại về chỗ cũ được.
- **Bạn chọn khi nào Claude phải hỏi.** Ở chế độ `auto` (nên chọn), Claude tự duyệt lượt thường và báo cho bạn; lượt nó xếp vào loại xoá hẳn một thứ, mở rộng quyền truy cập hoặc rủi ro lớn khác thì nó hỏi bạn trước. Khi bạn chưa chọn, bạn duyệt mọi lượt.
- **Cứ 5 lượt thì 4 lượt Claude tự làm trọn, không cần bạn ký.** Đó là 6.572 trên 8.247 lượt ở `auto` trên máy chúng tôi, trong khoảng mười tuần.

Đọc thêm: [BatonRun và hai chế độ](plugins/vibemaestro-sdlc/README.vi.md#batonrun) và [cách đếm số lượt](docs/research/kit-value.vi.md#chúng-tôi-tự-dùng-số-đếm-không-phải-phép-so-sánh).

Mọi phép thử trên trang này đều công khai, kèm cách đo, giới hạn và cả những chỗ kit không hơn: [kit so với Claude Code thuần](docs/research/kit-value.vi.md) · [câu trả lời chỉ ghi trong `kb/`](docs/research/sdlc.vi.md#khi-câu-trả-lời-chỉ-được-ghi-trong-kb).

## Cài đặt

Gõ lần lượt hai lệnh này trong Claude Code:

```
/plugin marketplace add vibemaestro/vibemaestro-kit
```
```
/plugin install vibemaestro-brain@vibemaestro
```

Vậy là có đủ hai plugin. Sau đó mở Claude Code trong repo của bạn và bảo nó dựng `kb/`. Git flow đã có sẵn, bạn không phải viết hay dán gì. Muốn cài từ shell hay từ bản clone, dùng Windows, hoặc cập nhật: [Cài đặt và cập nhật](docs/install.vi.md).

## Dùng lần đầu trong repo của bạn

Làm một lần, trong một phiên Claude Code mới mở ở repo của bạn:

1. **Bảo Claude dựng `kb/`** (skill `vibemaestro-sdlc:init-kb`). Nó hỏi các câu thiết lập, trong đó có ngôn ngữ của tài liệu, rồi tạo thư mục `kb/` và một file cấu hình nhỏ, không ghi đè gì. Kết quả được đẩy lên branch `chore/kb-init`: bạn mở pull request cho nó rồi merge.
2. **Bảo Claude thiết lập BatonRun trên máy này** (skill `vibemaestro-sdlc:bootstrap`; nên làm). Bạn ký một lượt chạy để thêm các luật quyền, từ đó các lệnh thường ngày của BatonRun thôi hỏi bạn; chữ ký và việc đổi chế độ thì vẫn hỏi ([chi tiết](plugins/vibemaestro-sdlc/docs/batonrun.vi.md#9-cài-đặt-quyền)). Cuối cùng Claude hỏi bạn chọn `auto` hay `manual`.
3. **Bảo Claude cài các cổng kiểm tra** (skill `vibemaestro-sdlc:install-gates`; mỗi repo một lần). Muốn merge qua đường có bảo vệ của kit thì pull request cần ít nhất một check xanh.

Rồi cứ nói thay đổi bạn muốn bằng lời thường.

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

Muốn hỏi, báo lỗi hay đề xuất, hãy mở một [issue](https://github.com/vibemaestro/vibemaestro-kit/issues). Kit không nhận pull request. Khi một phần của chính kit hỏng, Claude cho bạn biết đó là lỗi của kit chứ không phải của bạn, và đề nghị một lần viết giúp bản báo lỗi; bạn đọc lại, và chỉ bạn gửi được. Muốn chạy plugin từ một bản checkout hay bản fork, hoặc chạy các bộ test, đọc [DEVELOPMENT.vi.md](DEVELOPMENT.vi.md).

## Báo cáo bảo mật

Thấy một lỗ hổng hay một secret bị lộ, hãy báo riêng, đừng mở issue công khai: vào tab Security của repo, chọn [Report a vulnerability](https://github.com/vibemaestro/vibemaestro-kit/security/advisories/new).

## Giấy phép

Apache License 2.0: xem [LICENSE](LICENSE) và [NOTICE](NOTICE).
