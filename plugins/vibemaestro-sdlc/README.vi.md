[English](README.md) | Tiếng Việt

# vibemaestro-sdlc

Plugin Claude Code cho một phiên làm việc trong repo ứng dụng, đem lại một quy trình duy nhất: **intent → spec → plan → ship**. Plugin ghi lại điều người dùng yêu cầu, đòi một spec đã được duyệt trước khi viết code, chia việc lớn thành các task, rồi mở pull request kèm bằng chứng chạy. Quy trình, luật, hook và script đều nằm trong thư mục plugin. Lúc chạy, plugin không đọc repo nào khác.

Phiên bản: xem `.claude-plugin/plugin.json`. Ghi chú phát hành: [CHANGELOG.md](CHANGELOG.md). Giao diện đóng băng cho consumer tự động: [CONTRACT.md](CONTRACT.md).

## Plugin làm gì

Trong phiên mở ở repo ứng dụng, plugin làm sáu việc.

1. **Lúc mở phiên**, plugin giao cho phiên lõi làm việc ([workflow-core](rules/workflow-core.instructions.md)), danh mục luật, lời nhắc về chuỗi skill và lời nhắc về `kb/` của chính repo đó. Ở chế độ đời thường (bên dưới), phiên nhận [lõi đời thường](templates/everyday-core.md) thay vào đó, kèm một dòng nói chế độ chỉ cho Claude: người dùng không thấy dòng chữ cố định nào, và Claude nói chế độ bằng tiếng của người dùng khi cần. Thư mục không phải cây làm việc git của một developer (khóa hay `VIBEMAESTRO_PROFILE` đặt `developer`) nhận lõi và danh mục luật, nhưng không nhận lời nhắc về luồng làm việc của repo app và không nhận lời khuyên dựng `kb/`. Sau một lần nén, lõi được giao lại nguyên văn, danh mục luật chỉ còn các luật không hook nào nhắc lúc sửa file hay chạy lệnh (kèm một dòng nêu thư mục luật), và lời nhắc chuỗi skill còn một dòng. Việc này cần hai hook `SessionStart`, vì Claude Code giới hạn mỗi hook in ra tối đa 10.000 ký tự.
2. **Trước khi sửa file** (`Edit`, `Write`, `NotebookEdit`), plugin nhắc mọi luật có `applyTo` khớp file đó, và mọi file `kb/decisions/*.md` của repo có `applyTo` khớp.
3. **Trước khi chạy lệnh shell** (`Bash`), plugin nhắc mọi luật có `applyWhen` khớp lệnh. Luật có `level: block` thì chặn lệnh thay vì chỉ nhắc. Luật nào của plugin cũng không dùng `block`; luật của repo thì có thể.
4. **Trong phiên worker** (biến môi trường `VIBEMAESTRO_ROLE` mang giá trị `worker`, như một công cụ mở phiên thay bạn có thể đặt; phiên bạn tự mở không có. Cả hai biến `INTENT_SLUG` và `SEAT` cùng có giá trị vẫn đánh dấu phiên worker, kèm một dòng báo ngừng hỗ trợ: tín hiệu đó bị bỏ ở bản phát hành kế tiếp), plugin thêm một lời nhắc: ghi intent nguyên văn, viết spec, xin người duyệt, rồi mới sửa code. Đây là lời nhắc, không phải cổng chặn.
5. **Khi một subagent bắt đầu** (`SubagentStart`), plugin giao cho subagent một lõi ngắn tối đa 3.000 ký tự ([subagent-core](templates/subagent-core.md)): brief là hợp đồng, bằng chứng, tìm nguyên nhân gốc trước khi sửa, quét cùng loại lỗi, và các luật về test. Subagent không nhận chữ nào của lúc mở phiên. Các agent không sửa được code của bạn (`Explore`, `Plan`, `claude-code-guide`, `statusline-setup`, và [`researcher`](agents/researcher.md), [`blind-grader`](agents/blind-grader.md) của chính plugin) được bỏ qua.
6. **Trước khi một subagent bắt đầu** (`Agent`), plugin từ chối lời gọi loại `general-purpose`, `claude` hoặc `Explore`, hay không ghi loại, mà không ghi model: Claude Code sẽ chạy nó trên model của chính phiên, thường là model đắt nhất. Lời từ chối nói việc nào dùng model nào, rồi phiên gọi lại. Lời gọi có ghi model, fork và mọi loại agent khác đều qua, file agent của bạn mang một trong các tên đó và có đặt `model` cũng qua. Hook im khi bạn đặt `CLAUDE_CODE_SUBAGENT_MODEL` hoặc `CLAUDE_CODE_SUBAGENT_MODEL_FORCE`. Nó không thấy lời gọi ghi model mạnh quá mức cần, file agent không đặt `model`, và agent của workflow.

Tính chất của hook:

- Hook không bao giờ làm công cụ lỗi cứng. Mọi lệnh hook thoát với mã 0, kể cả khi đầu vào không phải JSON.
- Plugin hỏng (thiếu `rules/`, thiếu lõi) thì cảnh báo to ở đầu phiên. Plugin không giả vờ đã giao luật.
- Luật khớp được hiện một lần mỗi phiên, hiện lại sau một lần nén ngữ cảnh (nén làm mất nó khỏi ngữ cảnh), và một lần trong mỗi subagent, vì subagent giữ một bộ dấu riêng. Một lệnh bị chặn bởi `level: block` thì bị chặn mỗi lần.
- Hook còn cảnh báo khi bản checkout tụt sau nhánh upstream, thêm ghi chú về kích thước và về trang sổ khi bạn sửa file sổ, và thêm một dòng lúc mở phiên khi phép kiểm quyền BatonRun thấy thiếu gì đó.
- Hook im khi `.vibemaestro/sdlc.json` đặt `"hooks": "off"`. Mọi tệp như vậy từ thư mục của phiên đi lên tới gốc lịch sử git của nó (hoặc lịch sử lưu của kit) đều tính, dù một tệp gần hơn nói gì: thư mục con đặt nó thì tắt, kể cả khi lịch sử nằm ở thư mục cha, và lần lưu lặng lẽ làm từ bất kỳ đâu trong lịch sử đó bỏ thư mục con ấy ra (những lần lưu trước khi tắt vẫn giữ những gì đã lưu). Repo có hook tra luật riêng trong `.claude/settings.json` phải đặt `"hooks": "off"` hoặc gỡ chúng đi: hai bộ hook cộng dồn, không tự loại trùng.
- Luật của plugin khác đã cài và khai phụ thuộc vào plugin này được chính các hook này giao.

**Chế độ đời thường**, cho người làm việc thường chứ không làm phần mềm, được mô tả ở [Chế độ đời thường](#chế-độ-đời-thường).

Quy trình, theo skill:

```
intake → brainstorm (chỉ khi yêu cầu còn mơ hồ) → spec → plan (chỉ khi phải chia việc) → ship
```

Mọi yêu cầu thay đổi đều bắt đầu bằng `intake`. Chủ repo duyệt story; spec được duyệt trước khi có code (máy điều phối duyệt, hoặc người dùng một mình duyệt cùng story). Hành động đặc quyền (merge, đẩy lên registry, xóa) đi qua `batonrun`.

## Chế độ đời thường

**Chế độ đời thường** dành cho người làm việc thường với Claude (một báo cáo, một agent nhỏ, một bản demo, một bài nghiên cứu) chứ không làm phần mềm. Phiên của nó nhận một lõi bằng lời thường về việc giữ sổ trong `kb/`, không có luồng repo app, không có danh mục luật, và không được nhắc luật riêng của plugin khi sửa file hay chạy lệnh, trừ `token-thrift`; chốt bảo vệ cài đặt và chữ ký, luật và quyết định riêng của repo, và gói luật của các plugin phụ thuộc vẫn chạy như ở chế độ developer. Phiên worker hay phiên điều phối luôn là developer. Chế độ được chọn theo thứ tự: khóa `profile` của thư mục; thư mục có git remote là developer; `VIBEMAESTRO_PROFILE` của người dùng (`everyday` hay `developer`, trong khối `env` của cài đặt Claude Code), cho thư mục không có remote; còn lại, thư mục không phải repo git, hoặc repo do kit tạo, là đời thường, và repo đã có từ trước (cả repo mà git báo lỗi) là developer.

**Lưu ngầm.** Ở chế độ đời thường, một hook `Stop` (chạy nền) lưu thư mục sau mỗi lượt, tại chỗ, trong một lịch sử git do kit tạo ở đó và đánh dấu; nó không bao giờ ghi vào lịch sử có từ trước và không bao giờ đẩy đi đâu. Nó không lưu gốc ổ, thư mục nhà hay thư mục cha của nó, chính `Desktop`, `Documents`, `Downloads` hay một thư mục `OneDrive`, thư mục nằm trong repo khác hay thư mục git không đọc được, lần lưu đầu quá 2.000 file, thư mục có remote, hay lúc đang ghép dở hoặc HEAD rời; file mang tên bí mật thường gặp (khóa, file `.env`, credentials, token, mật khẩu) và thư mục sinh ra cồng kềnh không bao giờ được lưu (một danh sách bỏ qua riêng gồm các tên thường gặp: rà lịch sử trước khi chia sẻ). Lần lưu không giữ được bài, hay không chạy xong, được báo cho Claude ở lần mở phiên sau, và Claude nói với người dùng bằng tiếng của họ. Skill `history` liệt kê các bản lưu và chép bản người dùng chọn vào `ban-cu/<thời điểm>/` trong thư mục; nó không bao giờ ghi đè thư mục làm việc. `ban-cu/` của kit (hay `ban-cu-2/` và tiếp theo khi người dùng có `ban-cu` của riêng họ) chỉ chứa những bản cũ đó: nó có một tệp đánh dấu nói vậy, được ghi trong `.ignore` để công cụ tìm kiếm của Claude Code bỏ qua, và không được lưu; một thư mục của chính người dùng tên `ban-cu`, không có tệp đánh dấu, được lưu như mọi thư mục khác và không bao giờ bị ghi vào. Ở chế độ developer hook này không in gì và không ghi gì.

Giới hạn đã biết của lưu ngầm:

- `.gitignore` của chính bạn mà đưa lại một tên bí mật (ví dụ `!.env`) thắng danh sách của bản lưu, và tệp đó được lưu.
- Trên Linux, tên bí mật được so đúng hoa thường: `.ENV` hay `ID_RSA` vẫn được lưu.
- Chỉ các tên tiếng Anh Desktop, Documents và Downloads được che; cùng các thư mục đó mang tên ngôn ngữ khác thì không.
- Lần lưu đầu bị dừng đúng lúc giữa khi tạo lịch sử và khi đánh dấu để lại một lịch sử không dấu, và thư mục đó từ đó ở chế độ developer.

**Cuốn sổ.** Khi được nhờ lập sổ, skill `init-kb` dựng `kb/` ngay tại chỗ: thư mục chưa có lịch sử thì nó cho kit lưu một lần, rồi chạy `kb.py init --everyday`, lệnh này chỉ tạo `kb/current-state.md` và `kb/preferences.md` (không cấu hình, không luật, không thư mục nào khác), để Claude viết bằng tiếng của người dùng; `kb/preferences.md` chỉ ghi điều người dùng đã nói. Không worktree, không nhánh, không tự commit, không đẩy, không gate, không câu hỏi nào về merge hay CI; lần lưu ngầm kế tiếp giữ cuốn sổ. Thư mục chưa có tệp nào của người dùng thì nhận một dòng lời thường: sổ có khi thư mục có tệp đầu tiên.

Cuối mỗi việc, phiên ghi đè `kb/current-state.md` bằng nơi công việc đang đứng (chỉ trạng thái hiện tại, ngắn, không nhật ký). Khi một lượt đã đổi tệp mà bản đồ chưa đổi, một hook `Stop` thứ hai (`notebook_nudge.py`) nhắc phiên đúng một lần; nó không bao giờ lặp, còn chế độ developer và phiên có điều phối thì không nhận gì.

**Chuyển sang developer.** Khi muốn đưa bài lên GitHub:

1. Tạo một repo trống trên GitHub.
2. Nhờ Claude rà bí mật trong toàn bộ lịch sử trước khi đẩy: lưu ngầm bỏ qua các tên bí mật thường gặp nhưng không đọc nội dung tệp, và mọi bản lưu đều lên theo khi đẩy.
3. Nhờ Claude chuyển thư mục sang developer: Claude đặt `"profile": "developer"` trong `.vibemaestro/sdlc.json`, nối thư mục với repo đó và đẩy lên. Lõi đời thường cấm đẩy trong mọi trường hợp khác; chỉ lời nhờ này cho phép.

Từ phiên sau thư mục ở chế độ developer (thư mục có remote là developer, trừ khi `.vibemaestro/sdlc.json` của nó đặt `"profile": "everyday"`, thứ bước 3 thay đi), lưu ngầm dừng, và `kb/` dùng tiếp làm sổ của luồng developer. Thư mục bản cũ của kit không lên theo khi đẩy: nó bị loại bởi danh sách bỏ qua cục bộ của chính lịch sử, thứ không bao giờ được đẩy.

## Một việc hay nhiều việc

Plugin làm cho một người trên một máy, với `vibemaestro-brain` bên cạnh.

- **Một việc** chạy trong phiên bạn mở, từ `intake` đến một pull request nháp. Bạn duyệt story và spec trong một lần hỏi, và bạn merge pull request.
- **Nhiều việc cùng lúc:** skill `local-parallel`. Phiên chính mở một subagent cho mỗi việc, mỗi subagent trong một git worktree riêng, từ `intake` đến một pull request nháp, chuyển từng spec cho bạn, giữ hàng đợi, hậu kiểm từng pull request và merge nó bằng `kit:merge-pr`.

Plugin không cần plugin nào khác và không đọc repo nào khác.

### Worktree cũ tự dọn

Lúc mở phiên, nhiều nhất một lần mỗi 24 giờ cho mỗi clone, một lượt chạy nền xem các worktree nằm ngay dưới `.claude/worktrees/` của chính clone đó. Nó chỉ gỡ một worktree khi mọi điều sau đều đúng, và kiểm lại ngay trước khi gỡ:

- **Việc đã vào nhánh chính:** HEAD nằm trong nhánh mặc định của `origin` như lần fetch gần nhất, hoặc đúng là commit cuối của một pull request đã merge, vào branch nào cũng tính (hỏi bằng `gh`; không có `gh`, không có mạng hay gặp lỗi thì coi là chưa vào). Nhật ký của nó không có commit nào bị bỏ lại (do checkout, reset hay rebase bị huỷ) mà không branch hay tag nào giữ; commit đã amend thì không tính, commit mà rebase đã đưa đúng thay đổi ấy vào HEAD cũng không. Commit mà lần `git fetch` cuối chạy trong đó mang về cũng tính là bị bỏ lại, lấy từ đâu cũng vậy (git không nhớ các lần fetch trước). Commit cuối của một pull request đã merge thì không bao giờ tính.
- **Không còn gì dở:** không tệp sửa, đã stage hay mới, không merge, rebase hay bisect đang chạy, không có gì lạ trong thư mục git riêng của worktree (phần sửa mà autostash cất đi, một ref riêng), không khoá, không submodule, không kho git nào nằm bên trong, không tệp nào git được dặn bỏ qua hay bị một git filter khác LFS viết lại (nó có thể che một thay đổi). Cấu hình git của bạn không che được gì ở bước này, và nó so chính nội dung tệp, không so giờ của tệp.
- **Không tệp bị ignore nào có thể gây tiếc:** mỗi tệp nằm trong thư mục công cụ tạo lại được (một danh sách ngắn, `worktrees.remade` cộng thêm vào), hoặc giống từng byte tệp cùng đường dẫn ở cây chính. Tệp `.env*`, khoá hay chứng chỉ nằm ngay trong `build/`, `dist/` hay `target/` thì giữ worktree lại.
- **Không ai đang dùng:** không chương trình nào của tài khoản bạn đứng trong đó, và 24 giờ qua không có gì đổi. `git status` đơn thuần, như trình soạn thảo hay dấu nhắc lệnh vẫn chạy, không tính là đổi; một phiên, một lệnh Bash, một lần sửa tệp hay lời giao cho subagent có nêu tên worktree thì tính; lệnh chỉ chạm tới nó qua một mẫu (`worktrees/*`) hay qua một script thì không.

Có nghi ngờ là giữ. Lệnh gỡ là `git worktree remove` không `--force`: chỉ thư mục mất đi, mọi branch còn nguyên. Lần mở phiên sau nói một dòng: gỡ mấy cái, giữ mấy cái, dung lượng bao nhiêu, và có lần gỡ nào dừng nửa chừng vì có gì đó ghi vào thư mục; không có gì để nói thì im lặng, và chỉ nhắc riêng các cái được giữ khi chúng chiếm từ 1 GB, nhiều nhất 7 ngày một lần. Muốn xem các cái được giữ kèm dung lượng và lý do, hỏi Claude hoặc chạy `python3 "$SDLC/scripts/worktrees.py" list`; lệnh này không gỡ gì.

**Tắt** bằng `"worktrees": {"clean": false}` trong `.vibemaestro/sdlc.json`. Phiên worker (`VIBEMAESTRO_ROLE=worker`) không bao giờ dọn.

Giới hạn: không nhận ra tệp riêng tư nằm sâu hơn trong `build/`, `dist/` hay `target/`, hoặc ở bất kỳ đâu trong các thư mục khác của danh sách đó. Worktree đã vào nhánh chính mà lần `git fetch` cuối trong đó mang về một commit không branch hay tag nào giữ (branch ấy đã bị xoá hay viết lại, hoặc nơi lấy không phải remote) thì ở lại tới khi bạn gỡ. Lời commit bị hook từ chối hay viết dở mất theo thư mục. Một tệp bị ignore được ghi đúng khoảnh khắc giữa lần kiểm cuối và lệnh gỡ của git sẽ mất theo thư mục. Chương trình của tài khoản khác hay trong container chỉ được thấy qua những gì nó làm thay đổi. Trên macOS, việc tìm chương trình đang chạy dùng `lsof`. Trên Windows không gỡ gì và không báo dòng nào; lệnh liệt kê vẫn chạy.

## Yêu cầu

| Cần | Dùng cho | Ghi chú |
|---|---|---|
| Claude Code CLI (`claude`) | mọi thứ | đã thử với 2.1.290 |
| `python3` 3.8 trở lên | hook, `kb.py`, các lõi, các cổng | chỉ thư viện chuẩn; hook chạy qua `scripts/pyrun.sh`, trên Windows tìm cả `python` hay `py -3`, thiếu Python thì trả 0 kèm một dòng cho phiên |
| `git` | mọi thứ | quy trình làm việc trong worktree nằm trong repo |
| `bash` | các adapter `.sh` | đã thử trên Linux và macOS |
| `gh` (GitHub CLI), đã đăng nhập | `intake` (issue theo dõi), `ship` (mở PR), `install-gates` (kiểm runner), `batonrun` | quy trình viết cho GitHub |

Trên Windows (`bash` của Git for Windows, Python của chính Windows) các hook, chế độ everyday và baton đều chạy, kể cả hộp thoại của owner và lượt chạy có ký, như trên Linux và macOS. Hộp thoại đọc các tiến trình phía trên nó từ bảng tiến trình của chính Windows (dòng lệnh và thời điểm khởi chạy, không đọc thư mục làm việc hay môi trường), nên một tiến trình cha không đọc được thì hộp thoại bị từ chối. Những phần sau chưa chạy trên Windows và nói vậy trong một dòng: `pack` (tức là giữ một baton `project:` hay `user:`), giá trị tệp của một baton (một khóa `Params` kiểu `file`), và mọi kit baton trừ `kit:bootstrap`, `kit:permissions-upgrade`, `kit:branch-push`, `kit:label-create`, `kit:pr-update-branch` và `kit:workflow-dispatch` (engine của các kit kia chưa được chặn ở đó trước một chương trình trong thư mục làm việc). Launcher chưa được dùng trên Windows: các lệnh baton in ra ở đó chạy `python3 <baton.py>`.

## Cài đặt và cập nhật

Plugin nằm trong marketplace `vibemaestro`, id plugin `vibemaestro-sdlc@vibemaestro`.

```bash
claude plugin marketplace add vibemaestro/vibemaestro-kit
claude plugin install vibemaestro-sdlc@vibemaestro
```

Muốn dùng một bản sao cục bộ hoặc một bản fork, hãy đưa thư mục của nó cho `claude plugin marketplace add`. Cài xong, mở phiên mới trong repo ứng dụng. Kiểm bằng `claude plugin list`: dòng `Version:` là phiên bản đã cài.

Để cập nhật:

```bash
claude plugin marketplace update vibemaestro
claude plugin update vibemaestro-sdlc@vibemaestro
```

Rồi mở phiên mới. Bản cài được lưu cache, và `claude plugin update` báo `nothing to update` cho tới khi một bản phát hành đổi `version` (xem [Chính sách phiên bản](#chính-sách-phiên-bản)).

`vibemaestro-brain` khai phụ thuộc `vibemaestro-sdlc`. Cài nó là cài luôn plugin này.

## Bắt đầu nhanh

Mở một phiên trong repo ứng dụng và bảo Claude chạy skill `init-kb`. Skill ghi `kb/` (`intent/`, `specs/`, `plans/`, `decisions/`, một `README.md`, `current-state.md`), `.vibemaestro/sdlc.json` và một thư mục luật có một luật mẫu, commit chúng trên branch `chore/kb-init` và push lên. Nó không ghi đè gì và chạy lại an toàn. Merge branch đó trước để khởi đầu gọn; khi nó chưa được merge, `intake` cắt branch intent đầu tiên từ `chore/kb-init`, và pull request đó mang theo commit dựng khung. Rồi mô tả một thay đổi; lời nhắc lúc mở phiên chỉ Claude tới `vibemaestro-sdlc:intake`.

Gõ `/init` có sẵn trong một repo git chưa có `kb/`, hoặc dự án chưa có brain (khi đã cài `vibemaestro-brain`), thì Claude viết xong `CLAUDE.md` còn chạy `init-kb` và mở brain bằng `brain claim`; repo đã có cả hai, và mọi lời gõ khác, giữ nguyên.

Các script đứng sau skill cũng chạy tay được. Các lệnh dùng `$SDLC` cho thư mục plugin: bản đã cài, `~/.claude/plugins/cache/vibemaestro/vibemaestro-sdlc/<version>/`, hoặc `plugins/vibemaestro-sdlc` của một bản checkout. Trong phiên, các skill dùng `${CLAUDE_PLUGIN_ROOT}` cho cùng thư mục đó.

```bash
export SDLC=<thư mục plugin>
cd <repo ứng dụng của bạn>
python3 "$SDLC/scripts/kb.py" init --lang en --dry-run
python3 "$SDLC/scripts/install_gates.py" --dry-run
```

`kb.py init --dry-run` in những gì `init-kb` sẽ ghi, không ghi gì. Khi đã có config, `python3 "$SDLC/scripts/kb.py" config check` kiểm nó. `install_gates.py --dry-run` liệt kê các file cổng sẽ được ghi.

## Skill

Skill được gọi theo tên, `vibemaestro-sdlc:<tên>`. Chúng ghi vào `kb/` của repo bạn đang đứng.

| Skill | Việc làm | Kích hoạt khi |
|---|---|---|
| `init-kb` | Dựng `kb/` tự đủ và config của repo (`.vibemaestro/sdlc.json`, một thư mục luật). Chạy lại an toàn; `--adopt` cho repo đã có file quy trình. | repo chưa có `kb/`, thiếu một thư mục của nó, hoặc vừa dùng plugin |
| `intake` | Ghi yêu cầu bằng lời của người dùng thành `kb/intent/<ngày>-<slug>.md` (với story: story chủ repo duyệt, bằng ngôn ngữ repo đặt), tạo branch `intent/<ngày>-<slug>` và issue theo dõi. | người dùng giao một việc mới |
| `brainstorm` | Làm rõ yêu cầu mơ hồ. Với story, kết thúc bằng chính story trong intent (tối đa 3 câu hỏi, mỗi câu kèm đề xuất); việc khác thì ghi mục `Brainstorm result`. Không tạo file spec riêng. | yêu cầu còn mơ hồ hoặc cần chọn hướng |
| `spec` | Viết `kb/specs/<ngày>-<slug>.md`, suy ra từ intent, theo năm mục (mục tiêu, ràng buộc, tiêu chí theo hành vi trỏ về AC của story, rủi ro cần test phủ, điểm cần làm rõ), không có cách làm, và xin duyệt trước khi có code. | intent đã ghi và chưa có spec nào được duyệt |
| `plan` | Viết `kb/plans/<ngày>-<slug>.md`, mỗi PR một hàng (cách làm, AC giao, phụ thuộc, chỗ cần ký), plan sống; nối intent vào hàng; đọc trạng thái sống bằng `kb.py plan status`. | một chủ đề cần hai PR trở lên, hoặc có người hỏi trạng thái của nó |
| `ship` | Viết đè `kb/current-state.md`, chạy các lệnh nghiệm thu, ghi bằng chứng, rồi mở PR draft bằng `scripts/open-pr.sh`. | việc của một intent đã xong |
| `release` | Cắt PR release hoặc PR hotfix của một repo marketplace plugin bằng `scripts/release.py`; công bố bản release đã merge là bước riêng của repo. | hàng release của plan đến hạn, hoặc plugin đã cài cần hotfix |
| `install-gates` | Cài sáu cổng quy trình thành workflow GitHub kèm script. Hỏi cổng nào và runner nào. Không bao giờ ghi đè file của repo; `--update` nâng cấp các bản chép của chính plugin. | repo muốn có các cổng đứng sau luật |
| `batonrun` | Chạy một hành động ghi ra ngoài phiên thành một baton script: kiểm, diễn tập, ký, chạy, kiểm sau, ghi log. | merge, đẩy registry, xóa, force-push, đổi cấu hình plugin của người dùng |
| `bootstrap` | Dựng một máy cho BatonRun trong một run do chủ ký: launcher và khối quyền. Sau đó nó hỏi bạn một lần ai duyệt các run (xem [BatonRun](#batonrun)). `coordinator-bootstrap` là tên cũ của nó, bị bỏ ở bản phát hành kế tiếp. | một máy mới, hoặc kiểm quyền lúc mở phiên báo lỗi |
| `local-parallel` | Chạy nhiều việc cùng lúc trên một máy: mỗi việc một subagent (worktree riêng, `intake` đến PR nháp, model `agents.worker_model`); phiên chính giữ hàng đợi, chuyển lời duyệt spec, hậu kiểm từng PR và merge bằng `kit:merge-pr`. | người dùng muốn làm nhiều việc song song |
| `owner-sign` | Chỉ chủ gọi (`/vibemaestro-sdlc:owner-sign`, "ký các mục đang chờ"): liệt kê các run baton mà một phiên đã xếp hàng chờ chữ ký của chủ (`go --queue`) và mở một hộp thoại của chủ cho mỗi mục được chọn, trong phiên đã xếp mục hoặc một phiên khác: một phiên `claude` ở terminal, tiện ích Claude Code của VS Code hoặc app Claude desktop. | có run đang chờ chủ ký trong hàng chờ |
| `history` | Ở chế độ đời thường: liệt kê các bản lưu ngầm của thư mục bằng lời thường và chép bản được chọn vào `ban-cu/`, không bao giờ ghi đè thư mục làm việc; người dùng tự lấy tệp cần, và bản chép chỉ bị xoá khi họ đồng ý. | người dùng hỏi đã lưu những gì hay muốn lấy lại bản cũ của một tệp |
| `kit-feedback` | Cho biết lỗi là của bộ kit hay của bạn, hỏi một lần bạn có muốn báo không, soạn bản báo để bạn đọc, và đưa một link để chính bạn gửi. Xem [Khi chính bộ kit hỏng](#khi-chính-bộ-kit-hỏng). | một phần của bộ kit hỏng, hay bạn nói bộ kit làm bạn kẹt hoặc không làm điều nó hứa |
| `design-review` | Phương pháp của agent [`design-reviewer`](agents/design-reviewer.md): chạy app ở đúng head, nhìn một lần như người dùng lần đầu, rồi đo mọi màn bị chạm theo luật bạn khai, theo base và theo tiếp cận (tương phản, bàn phím, tên điều khiển, phóng 200 %), và trả `pass` hay `repair` kèm SHA đầy đủ. Luật, danh sách màn và lệnh chạy nằm trong một tệp của bạn, `.vibemaestro/design-review.md` ([mẫu](skills/design-review/project-file.md)); không có tệp đó thì chỉ spec đã duyệt, lời của chủ, chỗ tệ đi hay lỗi tiếp cận đo được mới thành phát hiện. Cần Node và Playwright sẵn có của repo bạn. | một thay đổi làm khác đi vẻ ngoài hay cách dùng một màn của app web |
| `blind-grading` | So hai hay nhiều phiên bản của một thứ AI làm ra, theo luật chấm của bạn ([các tệp của bạn](skills/blind-grading/project-files.md)). Các script (chỉ cần Python 3) kiểm luật chấm và bài làm, in cỡ của vòng chấm, làm sạch và xáo bài thành phiếu không tên, và để chìa khóa ở chỗ khác. Agent [`blind-grader`](agents/blind-grader.md) chấm từng phiếu; script kiểm điểm của nó, rồi báo, cho từng tiêu chí bạn chọn để quyết định, là khác rõ hay không, theo một luật in ra trước vòng chấm, và người chấm đoán trúng phiên bản bao nhiêu lần. Một người có thể chấm cùng những phiếu ấy. | cần so chất lượng hai hay nhiều phiên bản của một prompt, model, skill hay agent |

Các cách đọc `kb/` mà không nạp cả file: `kb.py find <từ khóa>`, `kb.py list [--type T] [--status S]`, `kb.py outline <file>`. Cả ba chỉ đọc.

## Cổng (gate)

Cổng là một script biến một luật thành đạt hoặc không đạt. Cổng thoát 0 khi đạt, 1 khi đỏ, 2 khi không kết luận được (không bao giờ xanh), 64 khi dùng sai, 65 khi config không hợp lệ. Trong CI, workflow đọc config từ nhánh **base** của pull request, nên một PR không thể nới cổng của chính nó bằng cách sửa `.vibemaestro/sdlc.json`.

`install-gates` (hoặc `scripts/install_gates.py`) cài sáu cổng này thành workflow trong `.github/workflows/` và script trong `.vibemaestro/gates/`:

| Cổng | Đỏ khi |
|---|---|
| `commit-discipline` | PR có hơn `commits.max_per_pr` commit; một file bị hơn `commits.max_touches` commit chạm vào; một nhánh phụ được merge vào bằng merge commit; một subject bắt đầu bằng `wip`, `fixup!`, `squash!` hoặc `amend!`; hoặc một vòng review bị rải ra nhiều commit. Một dòng `COMMIT EXCEPTION: <lý do>` trong thân PR chỉ miễn hai điều đầu. Luật: `commit-unit`. |
| `pr-sensitive` | thân PR, một comment của PR hoặc một commit message chứa secret, IP công khai, account ID, e-mail, số điện thoại hoặc đường dẫn thư mục home cá nhân. Đầu ra chỉ hiện giá trị đã che. Luật: `pr-no-leaks`. |
| `pr-title` | tiêu đề vi phạm `pr.title.pattern` hoặc `pr.title.max_len`; một branch ngoài `branch.intent_prefix` vi phạm `branch.pattern`; hoặc, khi `pr.title.intent_form: reject`, một PR ready đã mang code mà vẫn giữ tiêu đề của file intent. Mọi kiểm tra đều tắt theo mặc định. |
| `pr-body` | thân PR vượt `pr.body.max_chars`, phần tóm tắt vượt `pr.body.summary_max_lines` dòng, phần bằng chứng vượt `pr.body.evidence_max_lines` dòng, hoặc phần đuôi vượt `pr.body.tail_max_chars`; hoặc, với PR của một story (intent tìm ở base, không có thì ở head của PR, ghi `type: story`; AC là của head khi nó còn là story có AC, không thì của base), thiếu phần `tokens.criteria_heading`, một AC không có dòng `- [ ] AC<n>`, hay một AC được tick mà phần bằng chứng không nêu mã AC đó cũng không chứa code span nào của dòng đó (phép kiểm cần bộ đọc story của kit nằm cạnh cổng: trong plugin, hay repo đã cài `kb-check`; bản không có nó in WARNING rằng AC không được kiểm); hoặc một từ khóa đóng (`#N`, `GH-N`, và khi có `--repo` cả `owner/repo#N` hay URL của issue) nhắm vào một issue mà intent của nó ghi `type: story` ở base hoặc ở head. Luật: `pr-body-shape`, `before-ready`. |
| `pr-evidence` | không comment AI review nào ghim head hiện tại của PR (một comment vòng của owner, thành viên, cộng tác viên hoặc App riêng của repo mà `evidence.trusted_app` nêu tên, mà dòng đầu là `tokens.round_comment_prefix`, SHA đầy đủ của head, chữ review và một số vòng); hoặc PR đổi một đường dẫn của `evidence.ui_paths` mà không comment nào ghim head có `E2E pass` hay `E2E không chạy: <lý do 15+ ký tự>` (cả `E2E not run:`). Bằng chứng ghim một head cũ chỉ được tính khi head chỉ thêm các lần merge sạch của base và không gì khác (không xung đột nào giải tay, cùng patch-id), và cổng nói nó mang bằng chứng từ đâu. Số vòng được đếm, tối đa 3: comment review thứ tư là đỏ (`✗ round-cap`), còn vòng ba không có dòng `Round 2 defect: <lỗi gì>; reach: <ai viết đầu vào, bằng gì, qua đường vào nào>` (hay `Lỗi vòng 2: …; tầm với: …`) thì nhận một ghi chú. Sau bất kỳ vòng nào, comment mà dòng đầu có `fix check` (hoặc `kiểm sửa`) nằm ngoài ngoặc (`fix check of round N`) không phải là vòng: `Fix check: pass` (hay `Kiểm sửa: đạt`) thay cho review của bản sửa, còn lượt không có đúng dòng `Fix check: pass` hoặc `Fix check: defect: <what>; reach: <reach>` thì đỏ như một lỗi (`✗ verdict-missing`). Vòng hay lượt kiểm sửa mới nhất quyết định. Lỗi mà một lượt kiểm sửa tìm ra là đỏ (`✗ round-stop`; `✗ reach-missing` khi không nêu `reach:`) cho tới khi PR có thay đổi của riêng nó và sau đó, trên head, có một lượt kiểm sửa đạt hoặc một vòng có số lớn hơn vòng mà lượt đó nêu; khi ấy một dòng `fixed defect:` nêu lỗi. Khi PR không đổi gì của riêng nó, chỉ một vòng có số lớn hơn trên cùng head bác được lỗi đó, khi lượt báo lỗi đi sau đúng vòng nó nêu, và một dòng `note:` nêu cả hai. Một comment vòng hay kiểm sửa bị sửa sau khi đăng (`updated_at` của GitHub khác `created_at`) là đỏ (`✗ edited`: xóa nó và đăng một comment mới, rồi đăng lại mọi comment vòng, kiểm sửa và E2E đăng sau nó theo đúng thứ tự cũ), trừ khi lịch sử sửa của GitHub cho thấy lần sửa chỉ thêm chữ ở cuối. Comment của owner, thành viên, cộng tác viên, hoặc của App mà biến repo `PR_EVIDENCE_APP` nêu tên, trên một PR đã ready chạy lại check bằng chứng đỏ trên head. Luật: `pr-body-shape`, `before-ready`. |
| `dead-branches` | có hơn `dead_branches.max_merged_on_remote` branch trên remote đã nằm trong dòng chính. Cổng chỉ báo cáo và in lệnh dọn; không bao giờ xóa. |

Khi nào chúng chạy:
- Không chạy trên draft: chuyển sang ready (`ready_for_review`) mới bắt đầu một vòng. Vì vậy test liên quan chạy ở máy, và review với ngữ cảnh mới diễn ra, trước khi bạn chuyển PR sang ready; CI là cổng lúc ready. Ở repo public, `pr-sensitive` vẫn quét draft, vì một draft public đã lộ rồi.
- `pr-title`, `pr-body` và `commit-discipline` là ba bước của một job, `pr-gates` (một runner): cổng đỏ là bước đỏ của nó, và mỗi bước đều chạy dù các bước khác kết luận gì.
- Sửa PR chỉ chạy lại những job đọc phần vừa đổi: `pr-gates` khi tiêu đề, thân hay base đổi, `pr-sensitive` khi thân đổi.
- Một commit mới hủy các lần chạy của head mà nó thay thế. Không sự kiện nào khác hủy một lần chạy, và không sự kiện nào thế chỗ một lần đang chờ.
- Một lần chạy bị bỏ qua không kiểm gì: merge guard giữ kết luận của lần chạy thật gần nhất trên head đó, và một check bắt buộc chưa có lần chạy thật nào là đỏ.
- Một check bắt buộc chỉ được tính khi lần chạy của nó đã xét đúng nhánh đích mà PR merge vào: merge guard từ chối (`run-base`) lần chạy có thể do PR của nhánh khác, hay do PR khác cùng nhánh vào nhánh đích khác, sinh ra, và lần chạy bấm tay hay theo lịch. Lần chạy `push` hay check của app khác vẫn được tính, kèm một ghi chú, trừ với touch check, và không bao giờ thay cho lần chạy của chính PR đang đỏ hay chưa xong. Dòng báo nói cần làm gì, thường là đẩy một commit mới lên nhánh.

`install_gates.py` không bao giờ ghi đè file: file đã có được giữ nguyên, và `kept (differs)` đánh dấu file khác với thứ plugin sẽ ghi. Với `--update` nó thay các bản chép của chính plugin trong `.vibemaestro/gates/` (workflow, allowlist và danh sách signing-rules là của repo và vẫn được giữ), và chuyển một repo mà `pr-title`, `pr-body`, `commit-discipline` mỗi cổng có workflow riêng sang `pr-gates.yml`: nó xoá các workflow đó và đặt `pr-gates` vào chỗ tên của chúng trong `merge.required_checks`. Không có `--update` thì nó không ghi `pr-gates.yml` bên cạnh chúng, nên không cổng nào chạy hai lần; và `--only` còn cài cổng `signing-rules` (chỉ khi được gọi tên) hay cổng mà một plugin phụ thuộc khai trong `gates/install.json` của nó. Ngoài đó nó không ghi gì vào `.vibemaestro/sdlc.json`; nó in ra mỗi cổng đọc những key nào. Có `gh` thì nó kiểm tiếp, chỉ đọc, rằng biến repo tên `ci.runner_var` đã được đặt, và in một cảnh báo khi chưa.

`kb-check` là cổng opt-in: `install_gates.py --only kb-check` ghi `.github/workflows/kb-check.yml` và chép `kb.py`, các module nó nạp và `kb-check.pin` vào `.vibemaestro/gates/`. Workflow chạy trên mỗi PR ready, từ bản chép ở nhánh base và trên cây của PR: `kb.py check`, rồi `kb.py check links`. Chạy cả hai: `check` trần chỉ xét vòng đời tài liệu, còn một hàng plan story không có `Title`, có Title rỗng, dài hơn 80 ký tự hay có dấu backtick chỉ đỏ ở `check links`. File pin ghi commit của kit khi plugin là một bản git checkout (`-` với bản đã cài, vì nó không có `.git`) và sha256 của tập đã chép (băm `<tên>\0<byte>\0` của các file theo thứ tự tên). Bản chép không bao giờ bị ghi đè (`--update` thay chúng), và base chưa có `kb.py` (PR nhận cổng) thì nhận một cảnh báo và qua. Repo đã onboard từ trước nhận cổng cùng cách: một phiên chạy `install_gates.py --only kb-check` rồi mở PR, và một người merge, vì `.github/**` là lớp tin cậy.

Hai kiểm tra nữa chạy bên trong các script bạn vốn đã gọi, không phải workflow:

- `scripts/open-pr.sh` chạy giới hạn của `pr-body` và cổng sổ hiện trạng (`current_state.gate`) trước khi mở PR, và trên nhánh của một story tự viết phần tiêu chí từ các AC của story và `Part of #N` cho `issue: N` của intent (không bao giờ là từ khóa đóng: issue của story được đóng bằng tay khi intent ghi `status: done` và `kb.py check` xanh).
- `kb.py check current-state` kiểm khuôn của `kb/current-state.md`: không dấu hiệu lịch sử, và trần kích thước ở `current_state.limits`.

Cổng merge có bảo vệ (`gates/merge_guard.py`), bộ chạy ghi GitHub (`gates/gh_write.py`) và động cơ dựng máy (`gates/bootstrap.py`) không được cài vào repo. Chúng là động cơ của các kit baton `kit:merge-pr`, `kit:gh-write` và `kit:bootstrap`, do một phiên chạy qua BatonRun. Cổng merge chỉ merge một PR khi mọi điều kiện đều đúng (check xanh, head là SHA đã báo, không có đường dẫn bị cấm, không tụt sau base) và đọc luật của nó ở `merge.*`.

## Luật và cách hook giao luật

Luật là một file Markdown trong `rules/` có front matter nói khi nào áp dụng. Hook so file sắp sửa với `applyTo` (glob) và lệnh sắp chạy với `applyWhen` (biểu thức chính quy). `applyWhen: "reader:prints-long"` thì khớp qua bộ đọc lệnh của kit: nó đọc lệnh như shell đọc (ngoặc, dòng nối `\`, chú thích, thân heredoc, nhóm `( )`, ống và chuyển hướng) và bỏ cuộc, không khớp gì, sau nửa giây; nó không bao giờ chạy một biểu thức chính quy trên cả dòng lệnh. Nó đọc `if … fi`, `for`/`while`/`until … done`, `case … esac` và `{ … }` là nhóm, như `( )`, và bỏ qua `!` cùng các lệnh bọc `time`, `command`, `env`, `nohup`, `sudo` (viết không kèm tùy chọn) đứng trước chương trình. Các giới hạn đã biết: một `$( )` hay dấu huyền coi như đã bắt output kể cả khi output ấy được in (`echo "$(cat a)"` không nhắc); mọi ống đều tính là lọc, kể cả `| tee f` và `| less`. Luật khớp được hiện cho phiên ngay trước lệnh gọi công cụ, mỗi luật một lần mỗi phiên. `workflow-core` không có trường nào trong hai trường đó và được giao nguyên văn khi mở phiên.

| File luật | Tới tay khi |
|---|---|
| `workflow-core.instructions.md` | mở phiên |
| `coordinated-work.instructions.md` | ngừng hỗ trợ, bị bỏ ở bản phát hành kế tiếp. Mở phiên, chỉ trong phiên có điều phối: phiên worker, hoặc phiên có một plugin đang bật cùng marketplace, phụ thuộc plugin này và mang file `sdlc-coordinated` ở gốc; ngoài ra chỉ là một dòng danh mục |
| `git-process.instructions.md` | `git worktree add`, `intent-branch.sh worker-branch`, `git rebase`, `git merge`, `git commit --amend`, `git push --force` |
| `commit-unit.instructions.md` | `git commit`, `git rebase`, `git reset --soft`, `gh pr ready` |
| `pr-body-shape.instructions.md` | `gh pr create`, `gh pr edit`, `gh pr comment`, `open-pr.sh` |
| `pr-no-leaks.instructions.md` | `gh pr create/edit/comment/review/merge/close/reopen`, `gh issue create/edit/comment/close/reopen`, `gh api` ghi vào comments, pulls hoặc issues, `open-pr.sh`, `git commit` |
| `before-ready.instructions.md` | `gh pr ready` |
| `measurement-commands.instructions.md` | `gh pr/issue/run/release/workflow/label/repo list`, `grep -c`, `git log A..B` |
| `token-thrift.instructions.md` | một lệnh có output vào phiên mà không lọc (không ống, không tệp): `cat` một tệp, `gh api` không `--jq`, `-q`, `--template` hay `--silent`, `gh run view --log` hay `--log-failed`, `git log` không `-n`, `--max-count`, `--since`, `--after` hay `--until`; cả ở chế độ everyday |
| `test-quality.instructions.md` | sửa một file test của bất kỳ stack nào: dưới `tests/`, `test/`, `__tests__/` hoặc `spec/`, hoặc tên `test_*`, `*_test.*`, `*.test.*`, `*_spec.*`, `*.spec.*`, `*Test.*`, `*Tests.*` |
| `document-precedence.instructions.md` | sửa file dưới `kb/`, `docs/` hoặc một thư mục luật đã cấu hình |
| `public-tree.instructions.md` | sửa một file ngoài `kb/` và `public.private`, ở repo có đặt `public.private` |
| `current-state-shape.instructions.md` | sửa `kb/current-state.md` |
| `version-policy.instructions.md` | sửa `**/.claude-plugin/plugin.json`, `**/.claude-plugin/marketplace.json` hoặc `.changes/**` |
| `docs-final.instructions.md` | sửa một file `README*`, `DEVELOPMENT*`, `CONTRIBUTING*`, `SECURITY*` hoặc `CODE_OF_CONDUCT*` ở gốc, bất kỳ `README.md` hoặc `README.*.md` nào, hoặc một file dưới `docs/` |
| `batonrun.instructions.md` | lệnh đặc quyền chạy thẳng, trong số đó có `gh pr merge`, `gh repo delete`, `gh release delete`, `gh secret set`, `gh api` ghi, `docker push` (cả `buildx --push`), `claude plugin install/uninstall/update/marketplace`, `git push --force` hoặc `--mirror`, `BATON_PHASE=` gõ tay |

Mỗi luật nói gì, một dòng:

- `git-process`: worktree riêng nằm trong repo; một intent là một branch là một PR draft; một task là một commit; không push lên main, không force push; commit đã được review thì bất biến.
- `commit-unit`: một commit là một task hoặc một vòng sửa, không phải một buổi gõ phím; gộp các vòng sửa trước khi ready.
- `pr-body-shape`: thân PR là trạng thái hiện hành, viết đè mỗi vòng, và ngắn; lịch sử các vòng đi vào comment.
- `pr-no-leaks`: không secret, IP công khai, account ID, e-mail hay đường dẫn cá nhân trong thân PR, comment hoặc commit message.
- `before-ready`: trước khi ready cần bằng chứng chạy trên bản cuối, hiện trạng đúng, một review bằng context mới (giao việc theo [`skills/ship/reviewer-brief.md`](skills/ship/reviewer-brief.md)), một vòng; vòng hai chỉ khi vòng một tìm ra lỗi về tính đúng, và vòng hai đọc trọn các hàm đã đổi; vòng ba chỉ khi vòng hai, hoặc lần kiểm bản sửa (fix check) của nó, tìm ra lỗi như vậy; quét cùng loại lỗi cho mỗi lỗi đã sửa, dừng vá sau lần sửa thứ hai cùng một loại, và không tự merge.
- `measurement-commands`: chạy một ca chắc chắn dương làm đối chứng trước khi trích một con số đếm.
- `token-thrift`: đọc theo đoạn, lọc trước khi lệnh in, giao việc đọc nhiều cho subagent; luật không chặn lệnh nào.
- `test-quality`: mỗi test nêu chỗ hỏng nó bắt, giá trị mong đợi viết thẳng và một ca từ chối cho mỗi luật; đỏ trên main và xanh sau thay đổi; mỗi rủi ro spec liệt kê có một test; không test chỉ đọc chữ trong mã nguồn, câu chữ của spec hay chỉ kiểm mock; không bao giờ hoàn tác bản sửa để thấy đỏ; tìm nguyên nhân gốc trước khi sửa.
- `document-precedence`: khi hai tài liệu mâu thuẫn, supersession tường minh thắng, rồi tới mức ràng buộc, rồi tới ngày.
- `public-tree`: ở repo công bố cây của mình, mọi file ngoài `kb/` và `public.private` là public: không gì riêng tư, không trỏ vào `kb/`, không số issue riêng, và test chạy được chỉ từ cây đó.
- `current-state-shape`: file chỉ ghi trạng thái hiện hành, viết đè, có trần kích thước.
- `coordinated-work` (ngừng hỗ trợ, bị bỏ ở bản phát hành kế tiếp): chỉ khi một phiên điều phối giao việc cho một phiên thực thi mỗi pull request: các vai, brief là hợp đồng, bước hậu kiểm của phiên điều phối.
- `docs-final`: README và `docs/` là bản mô tả công khai cuối cùng của những gì đang có: không ngày tháng, lịch sử, quyết định, con trỏ vào `kb/` hay tên riêng tư; `kb/` giữ những thứ đó.
- `version-policy`: xem [Chính sách phiên bản](#chính-sách-phiên-bản).
- `batonrun`: xem [BatonRun](#batonrun).

Repo thêm luật riêng ở các thư mục liệt kê trong `rules.dirs` (`kb.py init` tạo `.vibemaestro/rules`). Luật của repo trùng tên thì thay luật của plugin. `rules.disable` tắt một luật theo tên; `workflow-core` không tắt được. Để chạy một lệnh mà luật `level: block` chặn, đặt tiền tố `RULES_GATE=off` ngay trong lệnh đó.

## Cấu hình

Config là một file tùy chọn ở gốc repo: `.vibemaestro/sdlc.json`. Không có file thì mọi giá trị mặc định bên dưới đều áp dụng. File được trộn lên các mặc định, nên chỉ cần liệt kê điều khác đi.

```json
{
  "schema": 1,
  "language": "en",
  "commits": { "max_per_pr": 10 },
  "agents": { "review_model": "fable" }
}
```

Quy tắc của định dạng:

- Một key lạ ở bất kỳ độ sâu nào là một cảnh báo, không phải một vấn đề: plugin bỏ qua nó, vì một plugin mới hơn có thể biết nó. Một key đã biết mang giá trị sai là một vấn đề. Key bắt đầu bằng `_` bị bỏ qua không cảnh báo, nên bạn có thể để một `_comment`.
- Tương thích (luật `config-compat`):
  - key mới là tùy chọn và có mặc định;
  - key đổi tên hay bị bỏ vẫn được đọc trong một khung ngừng dùng, và lời cảnh báo nêu key thay nó;
  - thay đổi phá vỡ thì nâng `schema`, và `python3 "$SDLC/scripts/kb.py" config migrate [--write]` đưa config lên.
  - Chỉ đặt một key mới trong một repo khi mọi plugin đọc nó (trên mọi máy và CI runner) đã ít nhất ở phiên bản sàn; trước đó mặc định được dùng.
- Vấn đề do bên gọi xử lý. Hook cảnh báo một lần mỗi phiên rồi chạy tiếp với mặc định. `kb.py` và các cổng thoát 65 và nêu tên key. Lõi branch và lõi PR thoát 64.
- Đọc một giá trị hiệu lực: `python3 "$SDLC/scripts/sdlc_config.py" get <key.chấm>`. Đọc mặc định của plugin cho một key, dù file nói gì: thêm `--default`.
- Kiểm file, và liệt kê cảnh báo (ví dụ một thư mục luật không tồn tại): `python3 "$SDLC/scripts/kb.py" config check`.
- `"language"` là `vi` hoặc `en`. Đó là ngôn ngữ của nội dung kb (story, spec, plan, quyết định), mọi phiên kể cả worker sandbox viết bằng nó, và nó đặt nhãn của thẻ story, tên các mục của spec, tiêu đề thân PR và các dòng luồng. Mặc định là `vi`; đặt `en` để dùng tiếng Anh. Key bạn đặt trong `tokens` thắng ngôn ngữ.

Subagent chạy trên model của đúng việc nó làm. Skill đọc `agents.<key>` và truyền làm `model` của công cụ Agent. Giá trị là một trong các alias `fable`, `opus`, `sonnet`, `haiku`.

Mọi key của schema 1, kèm mặc định của plugin. Chỗ nào mặc định phụ thuộc `language`, giá trị tiếng Anh nằm trong ngoặc.

| Key | Mặc định | Ý nghĩa |
|---|---|---|
| `schema` | `1` | Số schema của config, phiên bản lớn của định dạng. Plugin từ chối số lớn hơn của nó và nêu lệnh cập nhật cần chạy. |
| `hooks` | `"auto"` | `"off"` làm mọi hook của plugin im ở thư mục này và các thư mục con, và lần lưu lặng lẽ bỏ thư mục này ra. |
| `profile` | `"auto"` | `"everyday"` hay `"developer"` cố định chế độ của kit trong thư mục này; `"auto"` để kit tự chọn (xem [Chế độ đời thường](#chế-độ-đời-thường)). |
| `language` | `"vi"` | `"vi"` hoặc `"en"`: ngôn ngữ của nội dung kb (mọi phiên viết bằng nó) và của nhãn story, tên mục spec, tiêu đề thân PR, các dòng luồng. `kb.py init` ghi khoá này vào mọi config mới, `"en"` nếu không được trả lời, nên chỉ config tạo từ trước mới dùng mặc định. |
| `update_check` | `true` | `false` tắt lời nhắc cập nhật của bản cài public trong repo này, cho vibemaestro-sdlc và vibemaestro-brain (xem README của kit, mục Cập nhật). |
| `branch.intent_prefix` | `"intent/"` | Tiền tố của branch intent. |
| `branch.protected` | `["main", "master"]` | Các branch không bao giờ là head của PR và không bao giờ bị tính là chết. |
| `branch.pattern` | `null` | Regex mà branch head ngoài tiền tố intent phải khớp. Do `pr-title` dùng. |
| `pr.title.pattern` | `null` | Regex mà tiêu đề PR phải khớp (`open-pr.sh` và `pr-title`). |
| `pr.title.max_len` | `null` | Độ dài tối đa của tiêu đề PR. |
| `pr.title.intent_form` | `"allow"` | `"reject"` làm đỏ PR ready đã mang code mà vẫn giữ tiêu đề của file intent. |
| `pr.body.max_chars` | `3000` | Trần của thân PR tính bằng ký tự. `0` tắt giới hạn. |
| `pr.body.summary_max_lines` | `10` | Trần số dòng không rỗng của phần tóm tắt. `0` tắt. |
| `pr.body.evidence_max_lines` | `30` | Trần số dòng không rỗng của phần bằng chứng. `0` tắt. |
| `pr.body.tail_max_chars` | `4000` | Trần ký tự của phần đuôi: khối từ dòng `<!-- pr-body:tail -->` (`open-pr.sh --tail`) tới tiêu đề mục kế tiếp, đếm riêng, ngoài ba trần trên. `0` tắt. |
| `pr.draft` | `false` | `true` mở mọi PR ở trạng thái draft. |
| `pr.flow` | bốn dòng, dòng đầu đã tick | Bị bỏ qua: thân PR không có danh sách luồng; cổng `pr-evidence` kiểm bằng chứng. Config nào đặt nó sẽ nhận một cảnh báo. |
| `pr.tester_exempt` | `null` | Bị bỏ qua: miễn E2E là dòng `E2E không chạy: <lý do>` trong một comment ghim head (`pr-evidence`). Config nào đặt nó sẽ nhận một cảnh báo. |
| `pr.closing.keyword` | `"Closes"` | Từ khóa đóng của GitHub mà `open-pr.sh` viết trước số issue. Một trong `close`, `closes`, `closed`, `fix`, `fixes`, `fixed`, `resolve`, `resolves`, `resolved`. |
| `pr.closing.verify` | `true` | Sau khi mở PR, `open-pr.sh` đọc lại xem GitHub đã nối issue đóng chưa. |
| `pr.closing.tries` | `10` | Số lần đọc liên kết đó trước khi bỏ cuộc. |
| `pr.closing.wait_s` | `2` | Số giây giữa hai lần đọc. |
| `pr.closing.deadline_s` | `30` | Tổng số giây cho mọi lần đọc. |
| `commits.max_per_pr` | `15` | Số commit không-merge tối đa trong một PR (`commit-discipline`). |
| `commits.max_touches` | `4` | Số commit tối đa được chạm vào một file. |
| `commits.round_pattern` | `\bround\s*(\d+)\b` | Regex tìm số vòng review (nhóm 1) trong subject của commit. Subject được so khớp ở dạng chữ thường, bỏ dấu, `đ` thành `d`. |
| `current_state.path` | `"kb/current-state.md"` | File sổ hiện trạng. |
| `current_state.template` | `"ledger"` | `"ledger"` (chỉ trạng thái hiện hành, trần chặt) hoặc `"map"` (một bản đồ: không trần số dòng, 28000 byte, 400 ký tự mỗi dòng, không kiểm dấu hiệu lịch sử, một bảng năm cột bắt buộc). `map` cũng đặt `table`, nên không kết hợp được với `table_own_width: true`. |
| `current_state.limits.lines` | `120` | Số dòng tối đa; `null` là không giới hạn. |
| `current_state.limits.bytes` | `12000` | Số byte tối đa. |
| `current_state.limits.line_chars` | `200` | Số ký tự tối đa trên một dòng. |
| `current_state.limits.warn_ratio` | `0.85` | Từ tỉ lệ này của một trần, bộ kiểm in thêm dòng `WARNING` (mã thoát không đổi). |
| `current_state.forbid` | cả mười một dấu hiệu lịch sử | Id của các dấu hiệu lịch sử mà bộ kiểm từ chối (ngày, số PR, commit SHA, từ chỉ quá khứ, dấu cập nhật, tiêu đề lịch sử). |
| `current_state.forbid_patterns` | `[]` | Dấu hiệu bổ sung: các object gồm `id` và `regex`. |
| `current_state.table` | `null` | `{"columns": N, "required": bool}`: mọi bảng không thuộc một mục của `tables` phải có N cột; `required: true` còn đòi ít nhất một bảng. |
| `current_state.table_own_width` | `false` | `true` kiểm mỗi bảng không thuộc mục nào theo độ rộng dòng tiêu đề của chính nó. Nó là lựa chọn thay cho `table`: đặt `table: null` trước. |
| `current_state.tables` | `[]` | Kiểm tra từng bảng: tên cột, giá trị cho phép. |
| `current_state.no_empty_cells` | `false` | `true` từ chối ô bảng rỗng. |
| `current_state.exempt.min_reason_chars` | `0` | Độ dài tối thiểu của lý do sau dòng miễn `tokens.no_state_change`. |
| `current_state.watch` | `[]` | Tiền tố đường dẫn mà thay đổi phải đi kèm một lần sửa sổ, hoặc một dòng miễn. |
| `current_state.watch_exclude` | `[]` | Tiền tố nằm dưới một tiền tố được canh mà không bao giờ buộc phải sửa sổ. |
| `current_state.pages` | `null` | Glob của một thư mục phẳng chứa các trang sổ, ví dụ `kb/state/*.md`. |
| `current_state.page_limits.lines` | `null` | Số dòng tối đa của một trang; `null` là không giới hạn. |
| `current_state.page_limits.bytes` | `8000` | Số byte tối đa của một trang. |
| `current_state.page_limits.line_chars` | `400` | Số ký tự tối đa trên một dòng của trang. |
| `current_state.page_limits.warn_ratio` | `0.85` | Tỉ lệ cảnh báo của trần trang. |
| `current_state.inject` | `false` | `true`: hook SessionStart bơm mục lục hiện trạng vào lúc mở phiên và sau mỗi lần compaction. |
| `current_state.gate` | `"builtin"` | Cổng diff đứng sau `open-pr.sh`: `"builtin"`, `"off"`, hoặc `"external:<đường dẫn>"` (một script của repo). Script ngoài bị thiếu thì chặn. |
| `current_state.labels` | `null` | `{"regex": <có nhóm tên date>, "max_age_days": N}`: nhãn không có ngày, hoặc cũ hơn, sẽ bị cảnh báo. |
| `rules.dirs` | `[]` | Các thư mục luật của repo, tính từ gốc repo (`kb.py init` ghi `[".vibemaestro/rules"]`). |
| `rules.disable` | `[]` | Tên các luật cần tắt, có hoặc không có `.instructions.md`. |
| `public.private` | `null` | Các glob giữ riêng khi repo công bố cây của mình: repo công bố mọi file ngoài `kb/` và các glob này. `null` nghĩa là không công bố; `[]` là câu trả lời hợp lệ. Viết một thư mục là `dir/**`. Bật luật `public-tree`. |
| `evidence.ui_paths` | `null` | Các glob của đường dẫn UI trong repo, cho cổng `pr-evidence`: PR đổi một đường dẫn như vậy cần bằng chứng E2E ghim head. `null` nghĩa là không có UI, không đòi E2E. Chỉ đặt khi mọi plugin đọc config đã biết key này (luật `config-compat`). |
| `evidence.trusted_app` | `null` | Slug của GitHub App riêng của repo, cho cổng `pr-evidence`: comment vòng mà tài khoản bot của App đó đăng (login `<slug>[bot]`, kiểu Bot, đăng qua chính App đó) được tính như của một thành viên. `null` nghĩa là không App nào được tính. `github-actions` bị từ chối: mọi workflow của repo đều đăng dưới tên nó, kể cả workflow chép lại chữ do một PR viết. Đọc ở base; đặt biến repo `PR_EVIDENCE_APP` cùng slug để comment của App cũng chạy lại một check đỏ. Chỉ đặt khi mọi plugin đọc config đã biết key này (luật `config-compat`). |
| `evidence.exempt` | `null` | `{"app": "<slug>", "paths": [glob]}`, cho cổng `pr-evidence`: PR do tài khoản bot của App đó mở (login `<slug>[bot]`, kiểu Bot; nếu GitHub ghi một App trên PR thì phải là App đó) được qua mà không cần comment review hay E2E khi mọi file đổi được sửa tại chỗ dưới một glob của `paths` và toàn bộ diff của mỗi file là một dòng đặt image: `newTag: <tag>` hoặc `digest: sha256:<64 hex>` (kustomize `images`), hoặc `image: <tham chiếu>` nêu cùng image với tag hay digest khác; cùng khoá và thụt lề ở hai bên, không gì sau giá trị. Mọi thứ khác bị từ chối: `newName`, khoá khác, comment, hai dòng, file thêm, xoá hay đổi tên. Cổng xét ai mở PR, không xét ai đẩy commit vào nhánh của nó sau đó; miễn trừ chỉ giới hạn ở một dòng tag hay digest của cùng image dưới các đường dẫn được nêu. PR không được miễn có một dòng `not exempt:` nêu điều kiện hỏng, rồi các kiểm tra thường lệ. Thiếu `app` hoặc `paths` rỗng thì không miễn gì. Đọc ở base, nên PR tự thêm key cho mình không bao giờ được miễn. Chỉ đặt khi mọi plugin đọc config đã biết key này (luật `config-compat`). |
| `sensitive.allowlist` | `".pr-sensitive-allow"` | File các hash sha256 của giá trị mà cổng `pr-sensitive` được cho qua, mỗi dòng một hash kèm `# lý do`. Trong CI đọc từ nhánh base. |
| `sensitive.scan` | `["pr_body", "pr_comments", "commit_messages"]` | Những gì `pr-sensitive` quét. |
| `dead_branches.max_merged_on_remote` | `0` | Số branch remote đã merge mà còn sống tối đa trước khi `dead-branches` đỏ. |
| `worktrees.clean` | `true` | `false` tắt việc dọn worktree cũ trong repo này ([Worktree cũ tự dọn](#worktree-cũ-tự-dọn)). |
| `worktrees.remade` | `[]` | Tên các thư mục (có `/` ở cuối) và tệp bị ignore trong repo này mà công cụ tạo lại được, nên được mất theo worktree cũ, ví dụ `["sdkconfig"]`: tên đúng như trên đĩa, không phải đường dẫn hay mẫu. Chúng được cộng vào các tên có sẵn: `node_modules/`, `build/`, `dist/`, `target/`, `.venv/`, `venv/`, `__pycache__/`, `managed_components/`, `.next/`, `.gradle/`, `.tox/`, `.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/`, `.nx/`, `.turbo/`, `.parcel-cache/`, `.DS_Store`. Đọc ở cây chính. |
| `ci.runner_var` | `"CI_RUNNER"` | Tên biến repo chọn nhãn runner của các workflow đã cài. Các job cổng đã cài đọc trước biến tùy chọn `CI_GATE_RUNNER` (runner nhẹ cho các cổng) và lùi về biến này. |
| `ci.runner_default` | `"ubuntu-latest"` | Nhãn runner khi biến đó chưa đặt. Giá trị `"self-hosted only"` nghĩa là không có nhãn dự phòng: các workflow đã cài không ghi nhãn nào, và một lần chạy mà cả hai biến đều chưa đặt thì lỗi ngay từ đầu với thông báo nêu tên biến, thay vì chờ một máy hosted không bao giờ tới (cho tổ chức chỉ chạy runner self-hosted). Giá trị khác không phải nhãn (`[A-Za-z0-9._-]+`) thì cảnh báo, và install-gates từ chối. |
| `ci.backend` | `"github-actions"` | Backend CI mà cổng merge có bảo vệ đọc check từ đó: `github-actions` (giá trị dựng sẵn duy nhất) hoặc `external:<đường dẫn>`. Các workflow đã cài là GitHub Actions trong cả hai trường hợp. |
| `merge.deny_globs` | `null` | Các đường dẫn mà cổng merge có bảo vệ từ chối ở làn thường. `null` nghĩa là chưa đặt, và cổng từ chối chạy, trừ với PR thêm file cấu hình hoặc sửa nó để thêm mục `merge` (làn bootstrap); `[]` là một câu trả lời hợp lệ. `kb.py init` ghi các glob mặc định của kit: các workflow, `.vibemaestro/`, tên có chữ `secret`, `.claude/**` và `.mcp.json`. |
| `merge.admin_bypass` | `false` | `true` cho phép `--admin` ở cổng merge có bảo vệ. Nó không đổi điều kiện nào. |
| `merge.required_checks` | `[]` | Tên các check phải xanh. Rỗng thì đòi ít nhất một check run xanh. |
| `merge.planner` | `null` | `{"script", "inputs"}`: bộ lập kế hoạch test của repo, mà merge có bảo vệ chạy với `--behind auto` để xét một pull request tụt sau base. |
| `merge.touch_checks` | `[]` | Các check mà `touches` của merge có bảo vệ xét phát hiện: một đường dẫn bị deny, hay một run đỏ của một trong các check này, được merge mà không cần owner chỉ khi nó là một touch mà hàng được pull request nêu đã khai báo, dưới bản duyệt kế hoạch của owner (`baton.py sign --by owner --approve`). Mỗi check cần một mục `merge.touch_inputs`. |
| `merge.touch_inputs` | `{}` | Cho từng touch check, `{"workflow", "paths"}`: tệp workflow chạy nó và mọi đường dẫn mà kết quả của nó phụ thuộc (gate, những gì gate import, tệp danh sách). Một thay đổi ở đó không bao giờ được duyệt theo kế hoạch. |
| `merge.log` | `null` | Tên file của log merge trong thư mục state của người dùng; `null` nghĩa là `merge-log.jsonl`. |
| `merge.image_bump.enabled` | `false` | Bật làn image-bump của cổng merge có bảo vệ. |
| `merge.image_bump.tag_files` | `[]` | Các file mà làn này được đổi dòng, chỉ để dời tag của image đã cấu hình. |
| `merge.image_bump.tree` | `null` | Một tiền tố thư mục mà làn này cũng chấp nhận thay đổi bên dưới. |
| `merge.image_bump.revision` | `null` | `{"file", "pattern"}`: nơi làn này đọc revision mà nó kiểm. |
| `merge.image_bump.registry` | `null` | `{"backend": "ghcr", "host", "image"}`: registry nơi làn này kiểm tag mới đã tồn tại. |
| `rebase.identity` | `null` | `{"name", "email"}` dùng làm committer khi `intent-branch.sh integrate` phải rebase. Nó thắng biến môi trường. |
| `upstream_issues` | `true` | `false`: không phiên nào trong thư mục này đề nghị báo lỗi của bộ kit ([Khi chính bộ kit hỏng](#khi-chính-bộ-kit-hỏng)). |
| `intake.focus` | `"warn"` | `type:` (story, task, bug) và `focus:` (một trọng tâm đang mở của brain) của intent, ở `intent-branch.sh create-intent` và trong `kb.py check intent`: `"required"` từ chối intent thiếu chúng (rc 9), `"warn"` in một dòng WARNING rồi đi tiếp, `"off"` không đọc. Bản phát hành sau đặt mặc định là `"required"`. |
| `issue.code` | `null` | Mã 3 chữ của repo (3 chữ in hoa, như `KIT`). Khi đặt: `intent-branch.sh create-intent` mở issue trước, ghi khóa `<mã>-<số issue>` vào `key:` của intent và đặt tên branch `intent/<khóa>-<slug>`; file intent giữ tên có ngày, và `kb.py plan status` nối PR qua tên branch nào cũng được. `null`: branch vẫn là `intent/<ngày>-<slug>`, không có khóa. |
| `infra.label` | `null` | Nhãn mà issue kit mở cho việc cần hạ tầng giúp (runner, biến CI, runner group, secret, cluster, Cloudflare, Vault) mang: `intent-branch.sh create-intent` hoặc `retry-issue` với `--infra-blocked <cái bị chặn> --infra-tried <đã thử>`, hoặc `issue-create` của `kit:gh-write` với `"infra": true`. Repo có nhãn thì issue được gắn nhãn; không có thì tiêu đề mở đầu bằng `[<nhãn>] `. Không bao giờ tạo nhãn. Thân issue mang một dòng `Infra: blocked: <what> · tried: <what>`. `null`: không thêm gì. |
| `agents.review_model` | `"opus"` | Model của mọi bước review trước khi ready: mỗi vòng và fix check (`ship`, `before-ready`), và của agent [`design-reviewer`](agents/design-reviewer.md). Agent đó không có công cụ sửa tệp, nhưng có shell để chạy app của bạn: việc nó không sửa, không đẩy, không cài gì bằng shell chỉ là lời dặn cho model. Cũng là model của agent [`blind-grader`](agents/blind-grader.md), vốn chỉ đọc được tệp. |
| `agents.search_model` | `"haiku"` | Model của một lần tìm hay nghiên cứu chỉ đọc: phiên truyền nó cho agent [`researcher`](agents/researcher.md) (`brainstorm`, `plan`, phần đọc lớn). Danh sách công cụ giữ cho nó không sửa được gì; còn việc nó bỏ qua mệnh lệnh trong chữ nó đọc và không gửi nội dung riêng ra ngoài qua URL hay câu tìm kiếm thì chỉ là lời dặn model. |
| `agents.worker_model` | `"opus"` | Model của worker dựng một task (`plan`, `batonrun`, `workflow-core`). Đặt `"sonnet"` để mỗi task tốn ít hơn. |
| `review.second` | `"off"` | `/code-review` dựng sẵn (effort `high`) có chạy cạnh vòng review 1 trên cùng head không: `"off"`, `"high_risk"` (một file code đổi khớp `review.second_paths`) hoặc `"always"` (bất kỳ file code nào đổi). File code là mọi đường dẫn ngoài `kb/` không phải Markdown. `scripts/second_review.py <base>` đọc các đường dẫn mà `git diff <base>...HEAD` đổi và in `run: <lý do>` hoặc `skip: <lý do>`. |
| `review.second_paths` | `["plugins/*/scripts/**", "plugins/*/gates/**", "plugins/*/hooks/**"]` | Các glob rủi ro cao mà `"high_risk"` đọc (cú pháp glob của `merge.deny_globs`); `null` hoặc `[]`: không có. |
| `kb.intent_max_bytes` | `16384` | Số byte tối đa của một story (`kb/intent/*.md`): cả file, UTF-8. `kb.py check` cảnh báo từ 80 phần trăm và đỏ khi vượt, với file mà thay đổi chạm tới (file mới, hoặc phần thân đổi; chỉ đổi frontmatter thì không tính). File đã vượt mà thay đổi không chạm tới chỉ bị cảnh báo. Vượt: story giữ yêu cầu, AC và câu hỏi, chuyển ghi chú đọc code sang spec. |
| `kb.spec_max_bytes` | `32768` | Như trên cho spec (`kb/specs/*.md`). Vượt: tách theo service hoặc module. |
| `kb.plan_max_bytes` | `32768` | Như trên cho plan (`kb/plans/*.md`). Vượt: tách thành các đợt. |
| `kb.spec_warn_bytes` | `40000` | Đã bị bỏ: vẫn đọc được, không lỗi và không còn tác dụng; một cảnh báo chỉ sang `kb.spec_max_bytes`. |
| `tokens.summary_heading` | `"Tóm tắt"` (`"Summary"`) | Tiêu đề phần tóm tắt của thân PR. |
| `tokens.criteria_heading` | `"Tiêu chí chấp nhận"` (`"Acceptance criteria"`) | Tiêu đề danh sách tiêu chí. |
| `tokens.evidence_heading` | `"Bằng chứng chạy"` (`"Run evidence"`) | Tiêu đề phần bằng chứng. |
| `tokens.flow_heading` | `"Luồng"` (`"Flow"`) | Một tiêu đề mà `pr-body` đọc làm ranh giới mục khi thân PR có nó; thân do `open-pr.sh` viết không có. |
| `tokens.fixes_line` | `"Vá cho"` (`"Patch for"`) | Tiền tố dòng cho một issue mà PR vá nhưng không đóng. |
| `tokens.not_run` | `"KHÔNG CHẠY:"` (`"NOT RUN:"`) | Dấu mở đầu phần bằng chứng không chạy được. |
| `tokens.no_state_change` | `["NO STATE CHANGE:"]` | Các dấu của dòng miễn cho PR không đổi hiện trạng. |
| `tokens.commit_exception` | `"COMMIT EXCEPTION:"` | Dấu của dòng miễn ngưỡng số commit hoặc số lần chạm file. |
| `tokens.round_comment_prefix` | `"SHA:"` | Tiền tố của comment PR ghi một vòng review. |
| `tokens.evidence_cut` | `"… (cắt {n} dòng giữa) …"` (`"… ({n} lines cut from the middle) …"`) | Dấu thay đoạn giữa của một bằng chứng dài; `{n}` là số dòng bị cắt. |
| `tokens.not_run_note` | văn bản tiếng Việt (văn bản tiếng Anh) | Cảnh báo đặt trên phần bằng chứng bắt đầu bằng `tokens.not_run`. |
| `tokens.criteria_note` | văn bản tiếng Việt (văn bản tiếng Anh) | Ghi chú dưới danh sách tiêu chí; `{evidence}` là tiêu đề phần bằng chứng. |
| `tokens.spec.context` | `"Bối cảnh"` (`"Context"`) | Tiêu đề mục spec thứ nhất. |
| `tokens.spec.goal` | `"Mục tiêu"` (`"Goal"`) | Tiêu đề mục spec thứ hai. |
| `tokens.spec.out_of_scope` | `"Ngoài phạm vi"` (`"Out of scope"`) | Tiêu đề mục spec thứ ba. |
| `tokens.spec.criteria` | `"Tiêu chí chấp nhận"` (`"Acceptance criteria"`) | Tiêu đề mục tiêu chí chấp nhận, mục bắt buộc cuối cùng. |
| `tokens.spec.design` | `"Thiết kế"` (`"Design"`) | Tiêu đề mục thiết kế tùy chọn. |
| `tokens.spec.constraints` | `"Ràng buộc"` (`"Constraints"`) | Tiêu đề mục ràng buộc cứng của spec suy ra từ story. |
| `tokens.spec.risks` | `"Rủi ro cần test phủ"` (`"Risks to cover"`) | Tiêu đề mục rủi ro mà test phủ, trong spec suy ra từ story. |
| `tokens.spec.clarify` | `"Cần làm rõ"` (`"To clarify"`) | Tiêu đề mục điểm cần làm rõ của spec suy ra từ story. |
| `tokens.spec.evidence` | `"Bằng chứng chạy"` (`"Run evidence"`) | Tiêu đề mà tiêu chí cuối của spec dạng cũ phải nêu tên. |
| `tokens.spec.placeholder` | `"<ĐIỀN"` (`"<FILL"`) | Dấu của chỗ trống còn lại trong khung; `kb.py check spec` từ chối spec còn dấu này. |

## Chính sách phiên bản

Mục này áp dụng cho repo xuất bản plugin, như chính kit. Repo ứng dụng không cần nó.

- **Một pull request thường không sửa version.** Pull request đổi `plugins/<tên>/` thêm một file thay đổi `.changes/<slug>.md` thay vào đó:

  ```
  ---
  plugins: vibemaestro-sdlc
  level: patch
  upgrade: Tuỳ chọn: điều người dùng hiện có phải làm hay sẽ thấy khi cập nhật.
  ---
  Một dòng mà người dùng plugin đã cài hiểu được: điều gì đổi với họ.
  ```

  `level` là `patch` cho một bản vá, `minor` cho một tính năng, `major` cho thay đổi phá vỡ (với plugin này, một hàng của `CONTRACT.md` bị xóa hoặc đổi tên). Plugin 0.x được phép phá vỡ trong một bản minor. `upgrade` là tuỳ chọn; một file thay đổi đang chờ chỉ được sửa để thêm hay đổi dòng đó. `supersedes:` và `cancels:` cũng là tuỳ chọn: các file thay đổi trước đó, ghi tên không có ngày đầu và `.md` (không hai tệp thay đổi nào trùng tên đó), ngăn bằng dấu phẩy, mà thay đổi này thay thế hay hủy bỏ. Dòng và ghi chú nâng cấp của thay đổi bị thay rời khỏi bản phát hành công khai kế tiếp, nên dòng của file này ghi hành vi cuối; thay đổi bị hủy rời đi cùng dòng hủy, trừ khi điều nó hủy đã được công bố.
- **PR release** (skill `release`, do hàng release của plan khởi động) biến mọi file thay đổi đang chờ thành một bước version cho mỗi plugin, ghi các mục `CHANGELOG.md` (các dòng `upgrade` dưới `### Upgrade notes`), và đặt `Frozen at` trong `CONTRACT.md` khi bề mặt của nó đã đổi. Mỗi mục là hiện trạng cuối kể từ version công khai trước của plugin: một version đã cắt mà chưa công bố gộp vào lần cắt kế tiếp, và một dòng mà `supersedes:` hay `cancels:` nêu, hay một dòng đã công bố, bị bỏ ra. `release.py notes <plugin> <version>` in thân của bản phát hành công khai của version đó: mục CHANGELOG của nó và cách cập nhật.
- **Một lần gộp** (`cut --fold --public <owner/name>`) dành cho một release đã cắt mà chưa công bố: các file thay đổi đang chờ vào mục `CHANGELOG.md` của chính version đó thay vì nâng version. Tag `<plugin>--v<version>` của repo công khai cho biết version đã công bố chưa; khi tag đã có, lần gộp bị từ chối.
- **PR hotfix** rẽ từ nhánh `release`, nên tính năng chưa phát hành không bao giờ đi theo. Nó nâng một bản patch. Một PR back-merge từ `backmerge/<sha12>` đưa nó về main và merge bằng merge commit, không bao giờ squash.
- **Sau khi một trong hai merge**, một baton script do bạn ký dời nhánh `release` tới commit release, hoặc, sau một hotfix, đẩy `backmerge/<sha12>` và mở pull request của nó; repo công bố bản phát hành theo cách riêng của mình. Bản phát hành công khai của chính kit ghi version đã phát hành của từng plugin vào `plugin.json` của nó và gắn tag `<plugin>--v<version>`.
- Main luôn sẵn sàng phát hành sau mỗi lần merge, vì một release ship mọi file thay đổi đang chờ.

Các lệnh, chỉ đọc trừ khi có ghi chú:

```bash
python3 "$SDLC/scripts/release.py" check --public <owner/name>   # thay đổi này có là thay đổi thường, release, hotfix hay back-merge hợp lệ không?
python3 "$SDLC/scripts/release.py" plan --public <owner/name>    # một lần cắt sẽ làm gì ở đây (tag công khai cho biết điều gì đã công bố)
python3 "$SDLC/scripts/release.py" cut --public <owner/name>     # ghi cây làm việc thành một release
python3 "$SDLC/scripts/release.py" cut --hotfix   # tương tự cho một hotfix
python3 "$SDLC/scripts/release.py" cut --fold --public <owner/name>   # gộp các file thay đổi đang chờ vào một version đã cắt mà chưa công bố
```

`release.py check` chạy trong CI. Nó thoát 0 khi thay đổi khớp loại của nó, 1 khi đỏ, 3 khi phép kiểm không chạy được ở máy cục bộ (trong CI trường hợp đó là đỏ), 64 khi dùng sai.

## BatonRun

Một lần ghi ra ngoài phiên (ghi GitHub như merge, đẩy registry, đổi cấu hình plugin của người dùng, force push, xóa) là một **run**: một baton script duy nhất được kiểm, diễn tập theo kế hoạch nó khai, ký, chạy, kiểm sau, hoàn tác khi hỏng, và ghi log. Phiên tự chạy nó bằng `baton.py go <script>`; chủ không bao giờ bị giao dòng lệnh để gõ. Một số run cần chữ ký của chủ. Chế độ (`manual` hoặc `auto`) quyết định run nào, và chỉ chủ mới đổi chế độ. Viết tay một baton chỉ cần skill `batonrun`; chuẩn và danh mục run nằm ở [docs/batonrun.vi.md](docs/batonrun.vi.md).

Claude hỏi bạn một lần muốn chế độ nào, khi thiết lập xong (`bootstrap`) hoặc ở run đầu tiên dừng vì chưa chọn chế độ. Khi bạn chưa chọn, nó là `manual`. Cú bấm của bạn trong một hộp thoại đặt chế độ, và bạn đổi lại lúc nào cũng được:

- **auto** (nên chọn): Claude tự duyệt các run thường và báo cho bạn nó đã làm gì, ví dụ merge một pull request có mọi check đều xanh. Nó vẫn hỏi bạn trước khi xoá hẳn một thứ, mở rộng quyền truy cập hoặc làm một việc rủi ro lớn khác, ví dụ dùng một secret, công khai một thứ, viết lại lịch sử dùng chung, thanh toán, hay xoá dữ liệu, một repository hoặc tệp của bạn mà không có bản sao. Chính Claude nói một run thuộc loại nào; phép kiểm bắt được các lỗi thường gặp, không phải mọi lỗi.
- **manual**: bạn duyệt mọi run, kể cả run thường.

## Xử lý sự cố

Chạy các lệnh này trong repo đang có vấn đề. `$SDLC` là thư mục plugin (xem [Bắt đầu nhanh](#bắt-đầu-nhanh)). Thông báo của script theo `language` của repo: tiếng Việt, trừ khi `.vibemaestro/sdlc.json` đặt `"language": "en"`; một vài thông báo là tiếng Anh ở cả hai.

| Triệu chứng | Lệnh | Nó cho bạn biết |
|---|---|---|
| Plugin không nạp, hoặc bạn muốn biết version | `claude plugin list` | Trạng thái và dòng `Version:` của mọi plugin đã cài. `claude plugin install` thoát 0 ngay cả khi thiếu một phụ thuộc, nên hãy đọc lệnh này. |
| Manifest có vẻ hỏng | `claude plugin validate "$SDLC"` | `Validation passed`, hoặc điều gì sai. |
| Không thấy lời nhắc nào | `python3 "$SDLC/scripts/sdlc_config.py" get hooks` | `off` nghĩa là repo đã làm hook im. |
| Cảnh báo về config lúc mở phiên, hoặc một script thoát 65 | `python3 "$SDLC/scripts/kb.py" config check` | Key không hợp lệ và lý do, kèm các cảnh báo, chẳng hạn một key plugin này không biết (plugin mới hơn có thể biết: `claude plugin update vibemaestro-sdlc@vibemaestro`). |
| Một tài liệu trong `kb/` bị từ chối | `python3 "$SDLC/scripts/kb.py" check` | Lỗi vòng đời trong front matter, và story, spec hay plan mà thay đổi chạm tới nhưng vượt giới hạn byte (`kb.intent_max_bytes`, `kb.spec_max_bytes`, `kb.plan_max_bytes`). |
| Một spec bị từ chối | `python3 "$SDLC/scripts/kb.py" check spec <ngày>-<slug>` | Mục thiếu, rỗng hay sai chỗ; chỗ trống còn lại; tiêu chí không có lệnh. Mã thoát 65. |
| `kb/current-state.md` bị từ chối | `python3 "$SDLC/scripts/kb.py" check current-state` | Từng dòng vi phạm, hoặc kích thước vượt trần. Mã thoát 65. |
| Liên kết giữa intent, spec và plan bị hỏng | `python3 "$SDLC/scripts/kb.py" check links --base origin/main` | Các liên kết hỏng trong những file thay đổi của bạn. |
| `intent-branch.sh` thoát 3, 6 hoặc 7 | đọc thông báo | 3: `kb/intent/<slug>.md` chưa tồn tại. 6: branch đã có. 7: chạy sai chỗ, ví dụ `worker-branch` hoặc `integrate` trong cây chính thay vì một worktree liên kết. |
| `open-pr.sh` thoát 2, 3, 4, 5, 6 hoặc 66 | đọc thông báo | 2: thân PR vượt giới hạn `pr.body.*`, tóm tắt trống, hoặc một từ khóa đóng nêu tên một story. 3: thiếu bằng chứng. 4: cổng sổ hiện trạng từ chối. 5: không đứng trong worktree liên kết. 6: phép kiểm intent hoặc spec của story từ chối. 66: không đọc được file tóm tắt hoặc file `--tail`. |
| Kiểm version đỏ | `python3 "$SDLC/scripts/release.py" check` | Luật nào của loại thay đổi đó bị vi phạm. |
| BatonRun báo thiếu một quyền | `python3 "$SDLC/scripts/baton.py" permissions --check` | Mã thoát 7 và một dòng `fix:` kèm các lệnh cần chạy. `--print` hiện khối quyền, `--install-launcher` cài launcher. |
| Một cổng đỏ trong CI | chạy chính script đó, ví dụ `python3 .vibemaestro/gates/commit_discipline.py origin/main HEAD` | Phép đo nào hỏng. Mã thoát 2 nghĩa là không kết luận được. |
| Một lệnh bị luật `level: block` chặn | đặt `RULES_GATE=off` ngay trong lệnh | Bỏ qua khối chặn cho đúng lệnh đó. |

## Khi chính bộ kit hỏng

Bản cài công khai cho bạn biết khi lỗi là của bộ kit chứ không phải của bạn, và đề nghị báo lỗi một lần (skill `kit-feedback`).

- **Khi nào nó hỏi.** Hai trường hợp: một phần của vibemaestro-sdlc hay vibemaestro-brain bị hỏng (Claude thấy lỗi, hoặc bạn dán lỗi vào), hay bạn nói bộ kit làm bạn kẹt, bắt bạn làm điều vô lý hoặc không làm điều nó hứa. Nó không hỏi khi chương trình của bạn lỗi, máy thiếu một chương trình, một cài đặt viết sai, đĩa đầy, hay khi bạn chê bài Claude làm. Cùng một lỗi chỉ được hỏi một lần mỗi phiên, và khi đã biết có bản mới hơn thì nó đề nghị cập nhật trước.
- **Bản báo có gì.** Chuyện gì xảy ra, cách làm lại bằng ví dụ bịa ra, điều đáng ra phải có, bản đang dùng và hệ điều hành, bạn đã phải làm gì thay, và một dòng nêu phần hỏng của bộ kit cùng kiểu lỗi. Claude được dặn viết bản báo không kèm dữ liệu của bạn, và một bước kiểm tìm những gì có thể còn sót: địa chỉ thư, địa chỉ mạng, số điện thoại, khóa, đường dẫn, địa chỉ web, tên tài khoản, tên trong Git, tên máy, tên thư mục và tên repo. Bước kiểm này chỉ giúp thêm và có thể bỏ sót, ví dụ một loại khóa nó không biết hay tên một công ty. **Hãy đọc từng chữ trước khi gửi**: bạn là người quyết định rằng trong đó không có gì của riêng bạn.
- **Ai gửi.** Chính bạn. Claude đưa một link mở biểu mẫu của GitHub đã điền sẵn, trên một trang ai cũng đọc được; chưa bấm nút ở đó thì chưa có gì được gửi. Bạn cần tài khoản GitHub; không có thì Claude có thể lưu bản báo thành một tệp để nhờ người khác gửi. Lỗi đã có người báo thì bạn nhận trang đó và đoạn để bổ sung.
- **Điều ở lại trên máy bạn.** Khi một hook của bộ kit hỏng trong im lặng, nó giữ kiểu lỗi, chỗ lỗi trong tệp của chính bộ kit, số bản và thời điểm ở `~/.local/state/vibemaestro/kit-feedback/`, không bao giờ giữ nội dung thông báo lỗi, để phiên sau nói được với bạn. Tính năng này không đo đếm gì và không thêm lần gọi mạng ngầm nào: danh sách báo cáo công khai chỉ được đọc sau khi bạn nói muốn báo.
- **Tắt đi.** Bảo Claude đừng hỏi nữa, hoặc đặt `"upstream_issues": false` trong `.vibemaestro/sdlc.json` của thư mục. Bạn vẫn có thể tự yêu cầu báo lỗi.
- **Khi Claude không trả lời được chút nào** (tin nhắn nào cũng kết thúc bằng lỗi của bộ kit), hãy báo bằng tay: mở một [issue](https://github.com/vibemaestro/vibemaestro-kit/issues/new) với dòng lỗi đã bỏ đường dẫn và tên riêng, kèm số bản.

## Tài liệu liên quan

- [CONTRACT.md](CONTRACT.md): giao diện đóng băng cho consumer tự động, kèm mọi mã thoát.
- [CHANGELOG.md](CHANGELOG.md): mỗi bản phát hành đổi gì.
- [docs/batonrun.vi.md](docs/batonrun.vi.md): chuẩn BatonRun.
- [docs/ai-native-sdlc.vi.md](../../docs/ai-native-sdlc.vi.md): vòng đời phát triển phần mềm AI-native mà plugin này hiện thực.
- [docs/README.vi.md](../../docs/README.vi.md): mục lục tài liệu của toàn bộ kit.
- [README.vi.md của kit](../../README.vi.md) và [vibemaestro-brain](../vibemaestro-brain/README.vi.md): kit và các plugin còn lại của nó, phụ thuộc vào plugin này.
