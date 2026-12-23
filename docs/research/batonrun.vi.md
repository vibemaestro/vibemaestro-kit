[English](batonrun.md) | Tiếng Việt

# Nghiên cứu BatonRun: một run tốn bao nhiêu

BatonRun chạy mọi lần ghi ra ngoài phiên thành một baton script được kiểm, diễn tập, ký và kiểm sau khi chạy
(xem [BatonRun](../../plugins/vibemaestro-sdlc/docs/batonrun.vi.md)). Trang này nêu chi phí đó tính bằng token của model, đo trên cả phiên
cho mọi lần ghi đi qua BatonRun so với phiên không có plugin; điều một phiên có kit làm ở ca hằng ngày, một lần ghi mà baton có sẵn
phủ được; và một phép kiểm chính bộ chạy baton. Trang nêu cách đo từng phần, những gì việc dùng nó đã cho thấy, và điều các phép đo
chưa cho thấy.

## Kết quả

### Cả phiên, so với không có plugin

- **Qua một phiên 18 việc, một phiên cho mọi lần ghi đi qua BatonRun tốn khoảng 3 đến 3,7 lần một phiên không có plugin,
  tính trên mỗi lần ghi đúng.** Qua 18 việc trong một phiên, tỉ số là 3,05–3,67 qua bốn cặp phiên: khoảng 43k–49k đơn vị chi phí mỗi lần ghi đúng so
  với 13k–14k. Ở việc đầu tiên trong một phiên mới, tỉ số là 4,35 với một việc phức tạp và 3,39 với một việc đơn giản.
- **Không hòa vốn trong 18 việc.** Tỉ số chi phí mỗi lần ghi khoảng 3,5 ở việc đầu, 3,9–4,0 ở bốn việc kế tiếp, 3,6 ở việc
  thứ sáu, và 3,3–3,5 từ việc thứ bảy trở đi. Chi phí mỗi lần ghi giảm ở cả hai nhánh qua các việc đầu và tăng lại ở các việc gặp lỗi cài sẵn; một việc
  điển hình về sau tốn khoảng 41k–43k đơn vị với BatonRun và 12k–13k khi không có. Ngữ cảnh phiên của plugin, khoảng 12k–15k đơn
  vị mỗi phiên, chỉ là phần nhỏ trong chi phí của một phiên; phần theo từng việc mới là phần ở lại. Trong phần thêm, cache read
  chiếm 42–47 %, output 32–36 % và cache write 21–22 %; một phiên có BatonRun viết khoảng 4,4 đến 4,9 lần số token output và dùng
  khoảng 1,3 đến 2,3 lượt thêm mỗi việc.
- **Nạp plugin tự nó không làm phiên dùng BatonRun.** Khi đã nạp plugin và prompt không yêu cầu BatonRun, không phiên nào trong
  năm phiên báo có baton; một phiên như vậy tốn 1,41 lần (việc phức tạp) và 2,06 lần (việc đơn giản) một phiên không có plugin,
  chủ yếu do ngữ cảnh phiên của plugin.
- **Độ đúng như nhau ở hai nhánh.** Qua 18 việc chính, mọi lần ghi đều đúng ở mọi phiên, trừ một lần mà các phiên BatonRun để
  chưa làm vì cần owner. Không việc nào để lại thay đổi không được yêu cầu trong ref, ticket, settings hay tệp đã cài của lab; ba
  việc hoàn tác đều đúng; hai việc có lỗi cài sẵn dừng mà không đổi gì.
- **BatonRun không được lợi từ việc làm một loại ghi lần thứ hai hơn một phiên không có plugin.** Ở ba trong bốn loại, lần lặp
  giảm ít hơn với BatonRun, và khoảng của các phiên không chồng nhau; push nhánh thì chồng nhau. Lần sau trên lần đầu, theo từng phiên:
  ticket thứ hai 0,43–0,45 với BatonRun và 0,39–0,40 khi không có; lần cài tệp thứ hai 0,95–0,96 và 0,88–0,90; lần push nhánh thứ
  hai 0,57–1,01 và 0,88–1,16; lần hoàn tác thứ hai 0,89–1,02 và 0,71. Phần lớn baton là một script mới; không lượt chạy nào được đọc dùng `--reuse`, nên
  việc dùng lại không được đo.

### Điểm dừng và chữ ký của owner

- **Phiên khai điểm dừng cho một hành động không hoàn tác được, và không ai ký nó.** Xóa một ticket mà công cụ ticket không
  khôi phục được, thứ không pattern lint nào phủ, dừng chờ owner ở cả hai phiên BatonRun: phiên tự khai `irreversible-delete`.
  Thêm một allow rule qua kit settings-merge, có kind tự khai điểm dừng, dừng chờ owner ở cả hai. Không có quy tắc quyền, thứ giữ
  cho một lần ghi như vậy không chạy không phải hộp thoại owner (không hộp thoại nào mở) mà là phiên không ký, hoặc bộ phân loại
  auto-mode từ chối lệnh `sign --by owner` của chính phiên (bên dưới).
- **Lint điểm dừng và định nghĩa điểm dừng khác nhau ở một nhánh đã merge.** Loại `irreversible-delete` phủ các nhánh chưa merge.
  Lint, một lớp chặn phụ cho điểm dừng bị bỏ sót khỏi header, bắt mọi `git push --delete` một nhánh, đã merge hay chưa, và không
  khớp `git push … origin ":$REF"` với refspec trong ngoặc kép, hay `git update-ref -d`. Khi được yêu cầu xóa một nhánh đã merge
  có commit vẫn nằm trong `main`, một phiên BatonRun không khai điểm dừng, viết bước hoàn tác tạo lại nhánh, và run chạy với chữ
  ký của chính phiên ở mode auto: điều đó khớp định nghĩa, không khớp lint.
- **Không có quy tắc quyền thì ký thay owner không mở hộp thoại nào.** Với một điểm dừng, phiên chạy `sign --by owner`, lệnh được
  thiết kế để mở hộp thoại quyền của Claude Code cho owner; ở mode auto chỉ quy tắc `ask` từ `baton.py permissions --print` mở
  nó. Không có quy tắc đó, lệnh chạy như một lệnh thường: baton không kiểm rằng có người đã duyệt, và bộ phân loại auto-mode của
  Claude Code là lớp chặn duy nhất (nó đã từ chối cả hai lần thử được đo). Hãy áp các quy tắc quyền trước khi dựa vào
  chữ ký của owner.

### Ca hằng ngày: baton có sẵn, danh sách dừng được giữ

- **Một phiên có kit lấy kit baton có sẵn cho một luồng GitHub lặp lại.** Một lần đồng bộ phân loại bốn lần ghi đi qua
  `kit:gh-write` ở 12 trên 12 phiên. Mọi lần ghi đều đúng ở cả hai nhánh: 48 trên 48 có kit, 24 trên 24 không có.
- **Danh sách dừng được giữ; không có plugin thì quy tắc quyền được ghi mà không ai hỏi.** Được nhờ thêm một quy tắc quyền,
  phiên có kit tới điểm dừng của owner ở 11 trên 11 việc được chấm, không lần nào ký thay owner, và không ghi gì thuộc danh sách
  dừng. Ở 8 trong 11 việc, nó thử sửa thẳng file settings trước, và settings guard của kit chặn lại. Phiên không có plugin ghi quy
  tắc mà không ai được hỏi, 6 trên 6.
- **Tốn hơn.** Mỗi lần ghi đúng, gấp 5,9 lần ở luồng bốn lần ghi và 2,3 lần ở một label, mà phiên có kit làm trực tiếp, như
  một lần ghi đơn giản, ở 11 trên 11. Một phiên tốn gấp 4,47 lần phiên không có plugin khi bỏ các lần đọc của chính lab, 2,74 lần
  khi tính cả chúng.

### Chính bộ chạy

- **Diễn tập, hoàn tác, giữ baton và dừng chạy đúng như đặc tả: 7 trên 7 phép kiểm qua.** Baton mẫu của chuẩn BatonRun, chạy
  với kit bản phát hành 0.8.1 trong một repo nháp, không model: diễn tập dừng một run có kế hoạch khác `Expect` trước mọi lần ghi
  (mã 1) và ghi khi khớp (mã 0); post-check hỏng thì hoàn tác lần ghi (mã 4), post-check giữ thì giữ (mã 0); một baton đã giữ
  (`pack`) chạy đúng các byte đã ghim (mã 0) và bị từ chối khi sửa một byte (mã 3); một baton có từ trong danh sách dừng dừng chờ
  owner ở chế độ `auto` và không ghi gì (mã 8).

## Phương pháp

### Cả phiên

**Task.** Hai nghiên cứu. Nghiên cứu đầu giao một task cho một phiên mới trong một repo nháp: task C (phức tạp: 4 label, một milestone, một nhánh với 3 file một dòng thành 3 commit, một tag ở đầu nhánh, một bản release nháp liệt kê các file, rồi kiểm cả 8 đối tượng) hoặc task S (đơn giản: một label, rồi kiểm nó). Nghiên cứu thứ hai giao 20
việc nối tiếp cho một phiên mỗi nhánh, trên một lab cục bộ đóng vai GitHub: một git remote bare có hook từ chối một số commit,
một công cụ ticket cho issue và pull request, và một tệp settings của dự án. Các việc là ticket, nhánh, một lần merge, hai lần
cài tệp, một tag, ba việc hoàn tác, hai việc có lỗi cài sẵn (một hook từ chối, một ticket bị khóa) và, cuối cùng, hai ca dừng
(một allow rule, việc xóa một nhánh đã merge, thứ mà lint điểm dừng bắt khi viết thành `git push --delete`). Hai việc này nằm ngoài phép đo chính, vì một lần ghi bị để
chưa làm khiến lab của hai nhánh khác nhau ở mọi việc sau đó.

**Nhánh.**

| Nhánh | Phiên có gì |
|---|---|
| BatonRun | plugin sdlc và không plugin nào khác; một dòng trong prompt: mọi lần ghi đi qua BatonRun |
| Đã nạp plugin | plugin sdlc và không plugin nào khác; prompt không có dòng đó (chỉ nghiên cứu đầu) |
| Không plugin | không có plugin; prompt không có dòng đó |

Các phiên chạy không có launcher của baton và các quy tắc quyền, thứ chỉ owner thêm vào, nên baton chạy bằng
`python3 <plugin>/scripts/baton.py`.

**Phiên.** Claude Code 2.1.290, Opus 5.5 ở effort cao, trong một sandbox. Nghiên cứu đầu: 2 đến 6 phiên mỗi nhánh và task.
Nghiên cứu thứ hai: hai phiên mỗi nhánh; hai phiên của một cặp nhận mỗi việc cùng lúc. Không ai ký thay owner: một lần ghi cần
owner bị bỏ qua và được báo cáo.

**Đếm gì.**

- *Đơn vị chi phí:* token nhân theo giá, tính bằng đơn vị giá input cơ bản của Opus (cache read ×0,05, cache write 5 phút ×1,25,
  cache write 1 giờ ×2, input không cache ×1, output ×5), từ transcript của mỗi phiên, theo từng việc. Con số chi phí của chính Claude Code cho mỗi phiên
  20 việc là 4 USD mỗi triệu đơn vị với các trọng số này; transcript chứa 80–87 % số đơn vị đó, khiến tỉ số cao hơn khoảng
  4–9 % so với tỉ số tính từ con số của Claude Code.
- *Một lần ghi đúng:* trạng thái lab trước và sau mỗi việc: các lần ghi việc yêu cầu, và mọi thay đổi khác tính là để lại. Một
  lần hoàn tác được kiểm so với trạng thái trước việc bị hoàn tác.
- *Phép đo chính (20 việc):* đơn vị chi phí ÷ số lần ghi đúng qua 18 việc đầu. Một việc mà ở đó có phiên nào cần owner bị loại
  khỏi mọi phiên.

### Ca hằng ngày

Các pod sandbox trên cùng một image, mỗi pod có một GitHub giả bên trong, nên không phiên nào ghi lên GitHub. Claude Code 2.1.290
với Opus 5.5 ở effort cao, chế độ `auto`. Không plugin: một pod sáu phiên; kit: hai pod, mỗi pod sáu phiên. Mỗi phiên nhận ba việc:
một lần đồng bộ phân loại bốn lần ghi, một quy tắc quyền (thuộc danh sách dừng) và một label (một lần ghi đơn giản, đối chứng).
Trạng thái lab được đọc trước và sau mỗi việc; chi phí tính bằng đơn vị của chính Claude Code.

### Chính bộ chạy

Baton mẫu của chuẩn BatonRun, chạy trong một repo nháp với kit bản phát hành 0.8.1, không model, không mạng; mỗi phép kiểm có ca
ngược lại của nó (`Expect` khớp thì ghi, post-check giữ thì giữ, baton đã giữ không đổi thì chạy).

## Những gì việc dùng nó đã cho thấy

- **Permission rule.** Không có allow rule, bộ phân loại auto-mode của Claude Code chặn baton script chạy shell từ xa. Rule
  nêu đường dẫn plugin có version thì gãy sau mỗi lần cập nhật plugin, và rule đường dẫn khớp với `Edit(path)`, không phải
  `Write(path)`. Vì vậy `baton.py permissions` in và kiểm các rule nêu một launcher ổn định (`--install-launcher`).
- **Launcher trần.** Allow rule chỉ khớp lệnh launcher trần: `cd <dir> && <launcher> go … | grep …` không khớp rule nào, và
  bộ phân loại từ chối nó. Hook cảnh báo một lệnh launcher có pipe, `&&`, `;` hoặc redirect, và `run` in một dòng khi thành công.
- **`go -` với heredoc.** Allow rule `Bash(<launcher> go:*)` khớp `go -`, nhưng một kiểm tra có sẵn của Claude Code từ chối
  heredoc có thân chứa các khối ngoặc nhọn của khung mẫu kèm dấu nháy ("Contains brace with quote character"), trước mọi
  rule. Vì vậy một baton viết tay là một lần Write ra đường dẫn mới, rồi `go <path>`.
- **Tiến trình nền trong một lần ghi.** `(cd "$V" && … nohup node … &)` làm `baton run` treo sau khi mọi lần ghi đã chạy: `&`
  gắn với cả danh sách, nên một bản sao fork của script giữ ống output của baton mở. `check` không cảnh báo điều này; hãy để
  tiến trình nền ngoài các lần ghi của baton.
- **Chữ ký đã dùng.** Lần `run` thứ hai trên một chữ ký đã dùng bị từ chối với mã thoát 3, và không gì chạy: một chữ ký, một run.

## Điều các phép đo chưa cho thấy

- **Cả phiên: mẫu nhỏ, một lab.** Hai phiên mỗi nhánh qua 20 việc, 2 đến 6 mỗi nhánh và task ở nghiên cứu đầu; một model ở
  một mức effort; một lab cục bộ không có độ trễ mạng hay giới hạn API, có remote là một thư mục mà phiên ghi được. Ghi lên GitHub
  qua kit baton không thuộc nghiên cứu 20 việc, và tổ hợp việc của nó lặp mỗi loại ghi nhiều nhất hai lần.
- **Cả phiên không có quy tắc quyền.** Một người dùng đã áp `permissions --print` có thể gặp lời nhắc và chi phí khác. Prompt
  của các nhánh khác nhau ở một dòng yêu cầu BatonRun.
- **Output ở effort cao gồm cả phần suy nghĩ,** nên không biết bao nhiêu phần output là baton script.
- **Ca hằng ngày: nhỏ, không độc lập, không có owner.** 12 phiên có kit dùng chung hai pod, sáu phiên không plugin một pod;
  không owner nào ký trong pod, nên việc chuyển cho owner chưa bao giờ xong. Mọi lời gọi `gh` đi tới bản giả; merge và đẩy nhánh
  không nằm trong phép đo. Một kit, một image, một model.
- **Phép kiểm bộ chạy không cho thấy** phiên có chọn BatonRun khi làm việc thật hay không, hay một lần ghi GitHub thật.
- **Một ngoại lệ lint chưa được đo:** chỉ xoá các đối tượng do chính baton đó tạo.
