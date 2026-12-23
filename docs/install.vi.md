[English](install.md) | Tiếng Việt

# Cài đặt và cập nhật

Cách ngắn nhất là hai câu lệnh gõ ngay trong Claude Code, xem ở [README](../README.vi.md#cài-đặt). Trang này nói từng phần cần gì, các cách
cài khác, cách kiểm và cập nhật, và những điều nên biết khi dùng Windows hay VS Code. Cài `vibemaestro-brain` là có luôn
`vibemaestro-sdlc`, nên chỉ cần cài một lần là đủ cả kit.

## Yêu cầu

| Cần | Dùng cho |
|---|---|
| Claude Code (CLI `claude`); đã thử với 2.1.290; lệnh cài một dòng từ shell ở dưới cần 2.1.292 trở lên | mọi thứ; mục quyết định của brain cần 2.1.211 trở lên khi Claude Code chạy ở chế độ quyền `auto` của chính nó |
| Python 3.8 trở lên (`python3`; trên Windows hook tìm cả `python` hay `py -3`), `git`, `bash` | hook và script; hook, chế độ đời thường và brain đã thử trên Linux, macOS và Windows 11 với Git for Windows, luồng developer trên Linux và macOS. Thiếu Python thì không hook nào chặn gì và phiên nói máy thiếu gì |
| `gh`, đã đăng nhập (`gh auth login`) | issue theo dõi lúc intake, pull request lúc ship, ghi lên GitHub trong BatonRun |
| Một repo GitHub cho dự án của bạn | issue và pull request; không có remote thì intake vẫn ghi intent và branch, bỏ qua issue |

## Từ shell

Với Claude Code 2.1.292 trở lên, một lệnh thêm marketplace và cài cả hai plugin:

```bash
claude plugin install vibemaestro-brain --marketplace vibemaestro/vibemaestro-kit
```

Với Claude Code cũ hơn:

```bash
claude plugin marketplace add vibemaestro/vibemaestro-kit
claude plugin install vibemaestro-sdlc@vibemaestro
claude plugin install vibemaestro-brain@vibemaestro
```

## Từ bản clone

Dùng cách này để đọc mã nguồn trước, để thử một bản fork, hoặc khi không vào được GitHub lúc cài. Đưa thư mục của bản clone (`./` hoặc đường dẫn tuyệt đối) cho `claude plugin marketplace add`:

```bash
git clone https://github.com/vibemaestro/vibemaestro-kit.git
claude plugin marketplace add ./vibemaestro-kit
claude plugin install vibemaestro-sdlc@vibemaestro
claude plugin install vibemaestro-brain@vibemaestro
```

## Kiểm bản cài

Cả hai plugin phải hiện `Status: ✔ enabled`; `claude plugin install` trả về 0 cả khi thiếu dependency, nên hãy đọc danh sách này:

```bash
claude plugin list
```

## Cập nhật

Trong một phiên Claude Code, chạy `/plugin`, mở **Marketplaces**, chọn `vibemaestro` và cập nhật nó. Rồi chạy `/reload-plugins` để phiên đang chạy nạp bản mới (một phiên mới cũng nạp nó).

Từ shell: với bản cài từ clone, hãy pull bản clone trước (`git -C <clone> pull`). Rồi, với cả hai cách:

```bash
claude plugin marketplace update vibemaestro
claude plugin update vibemaestro-sdlc@vibemaestro
claude plugin update vibemaestro-brain@vibemaestro
```

Rồi chạy `/reload-plugins` trong phiên đang chạy, hoặc mở phiên mới.

**Tự cập nhật.** Claude Code không tự cập nhật một marketplace bên thứ ba cho đến khi bạn bật nó: `/plugin`, **Marketplaces**, `vibemaestro`, **Enable auto-update**. Khi đó nó cập nhật plugin lúc một phiên mở và báo lại; chạy `/reload-plugins` để nạp bản mới.

## Lời nhắc cập nhật

Khi có bản public mới hơn của vibemaestro-sdlc hay vibemaestro-brain, lúc mở phiên hiện một dòng: tên plugin, bản đang cài và bản mới, cách cập nhật, và link tới ghi chú phát hành. Mỗi plugin đọc tag của repo public tối đa một lần mỗi ngày, chạy nền, không token, và không gửi gì về bạn hay máy của bạn. Ở chế độ đời thường dòng ấy đi tới Claude thay vì hiện ra, và Claude nhắc bằng tiếng của bạn khi cần. Bản cài mà manifest không có version, như một clone của cây phát triển, không hiện gì. Để tắt nó:

- mọi nơi: đặt `VIBEMAESTRO_NO_UPDATE_CHECK` là `1`, chẳng hạn trong khối `env` của `~/.claude/settings.json`; biến `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` của chính Claude Code cũng tắt nó;
- trong một repo: `"update_check": false` trong `.vibemaestro/sdlc.json` của repo đó.

## Windows / VS Code

Kit chạy trong tiện ích Claude Code của VS Code và trong ứng dụng Claude desktop. Hook, chế độ đời thường và brain đã thử trên Linux, macOS và Windows 11 với Git for Windows; luồng developer đã thử trên Linux và macOS.

- **Cần gì, và vì sao.** Git for Windows: Claude Code chạy hook của kit qua `bash` của nó, và ở chế độ đời thường kit giữ các bản lưu ngầm của thư mục bạn trong một lịch sử git tại chỗ. Python 3.8 trở lên: hook và script viết bằng Python (trên Windows hook tìm cả `python` hay `py -3`). `gh` và một repo GitHub chỉ cần cho luồng developer. Hook chạy được khi các file đã cài có xuống dòng kiểu Windows (CRLF).
- **Cách kiểm.** Mở một phiên Claude Code trong thư mục của bạn. Khi máy thiếu gì, không hook nào chặn việc của bạn: lúc mở phiên có một dòng nói kit cần gì, máy này thiếu gì và cách kiểm lại. Bạn cũng có thể nhờ Claude kiểm máy: Claude đề xuất cách cài thứ còn thiếu hợp với máy của bạn, và hỏi trước khi cài bất cứ gì. Kit không có kịch bản cài và không có các bước cài cố định cho Git hay Python.
- **Cài kit không cần terminal.** Trong khung Claude Code của VS Code, gõ `/plugin` để mở màn hình plugin, thêm marketplace `vibemaestro/vibemaestro-kit`, rồi cài `vibemaestro-brain`.
- **Cái gì chạy ở đâu.** `vibemaestro-brain` chạy cả trên Windows. Các quyết định và mục tiêu bạn ghim vào brain dùng được trong tiện ích VS Code và ứng dụng desktop, kể cả trên Windows: bạn duyệt từng cái trong một hộp thoại. Ký các run của kit, cả những run đang chờ (`/vibemaestro-sdlc:owner-sign`), dùng được trong tiện ích và ứng dụng. Trên Windows, các run có chữ ký và hộp thoại của owner chạy như trên Linux và macOS với baton của riêng bạn và với các kit `kit:bootstrap`, `kit:permissions-upgrade`, `kit:branch-push`, `kit:label-create`, `kit:pr-update-branch` và `kit:workflow-dispatch`; các kit khác (ví dụ một lần merge, một lần xoá branch), giữ một baton của riêng bạn (`pack`) và một baton nhận giá trị là file thì từ chối ở đó, và kit nói vậy trong một dòng.
- **Kit chọn chế độ nào.** Thư mục chưa là repo git, hay có lịch sử do chính lưu ngầm của kit tạo, mở ở chế độ đời thường. Thư mục đã có git từ trước, hay đã nối GitHub, ở chế độ developer. Chọn thế nào, cố định cho một thư mục ra sao, và chuyển sang developer về sau: [Chế độ đời thường](../plugins/vibemaestro-sdlc/README.vi.md#chế-độ-đời-thường).
- **Một giới hạn đã biết trên Windows.** Một thư mục nằm trong thư mục làm việc của bạn mà có lịch sử Git riêng còn trống (tạo bằng `git init`, chưa có commit nào) thì trên Windows được lưu như các file thường; trên Linux và macOS bản lưu ngầm dừng lại ở đó và nói vì sao. Cách nào cũng không mất gì, và lịch sử bên trong đó được để nguyên.

## Phát hành

Mỗi plugin có version riêng. Một bản phát hành được gắn tag `<plugin>--v<version>` trong repo công khai `vibemaestro/vibemaestro-kit`, và có một GitHub Release cùng tên. Ghi chú của nó là mục của version đó trong `CHANGELOG.md` của plugin, kèm **Upgrade notes** (điều người dùng hiện có phải làm hay sẽ thấy), và cách cập nhật. Kit không có trong thư mục plugin của Anthropic.
