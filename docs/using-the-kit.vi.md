[English](using-the-kit.md) | Tiếng Việt

# Dùng kit

vibemaestro-kit là một marketplace của Claude Code, tên `vibemaestro`, gồm hai plugin. Kit dành cho một người làm phần mềm bằng
Claude Code trên một máy, với một seat Claude. Khi chạy, hai plugin không cần repo nào khác. Bạn cứ nói điều mình muốn bằng lời
thường; Claude tự chọn skill.

## Luồng làm việc

Mô tả một thay đổi bằng lời thường. Claude chỉ hỏi bạn ở chỗ cần một người quyết:

```mermaid
flowchart LR
  A["Bạn mô tả thay đổi"] --> B["Intent ghi nguyên văn"]
  B --> C["Spec: bạn duyệt"]
  C --> D["PR kèm bằng chứng, review ngữ cảnh mới"]
  D --> E["Bạn merge"]
```

1. **Intake.** Claude ghi nguyên văn yêu cầu của bạn thành `kb/intent/<date>-<slug>.md`, tạo branch `intent/<date>-<slug>` trong một git worktree riêng, và mở một issue theo dõi.
2. **Brainstorm**, chỉ khi yêu cầu còn mơ hồ. Claude hỏi những câu chọn ra hướng đi và ghi câu trả lời vào intent.
3. **Spec.** Claude viết `kb/specs/<date>-<slug>.md` từ intent theo năm mục: mục tiêu, ràng buộc, tiêu chí theo hành vi ("khi … thì …"), rủi ro mà test phải phủ, và điểm cần làm rõ; không có cách làm. **Bạn duyệt spec trước khi sửa bất kỳ dòng code nào**, hoặc nói cần đổi gì.
4. **Plan**, chỉ khi việc cần nhiều pull request: một file plan, mỗi pull request một dòng.
5. **Ship.** Claude làm việc, cập nhật `kb/current-state.md`, chạy các lệnh nghiệm thu và mở một pull request nháp kèm output thật của chúng làm bằng chứng.
6. **Review.** Trước khi pull request rời trạng thái nháp, một subagent có ngữ cảnh mới review diff cuối; phiên sửa những gì nó tìm ra, rồi chuyển pull request sang ready và báo bạn. Chuyển sang ready khởi động các cổng CI, nếu bạn đã cài.
7. **Merge.** Phiên đã viết thay đổi không tự merge nó. **Bạn merge pull request đã ready**, sau khi đọc, hoặc qua merge có bảo vệ `kit:merge-pr`, vốn cần một check xanh.

Muốn làm nhiều việc cùng lúc, hãy gọi `vibemaestro-sdlc:local-parallel`: phiên chính chia việc, mở một subagent cho mỗi việc, chuyển từng story và spec cho bạn, kiểm lại từng pull request và merge nó qua `kit:merge-pr`. Ở chế độ `auto`, nó tự merge những pull request có mọi check đều xanh, trừ pull request đổi workflow, cài đặt dự án của Claude Code hay một đường dẫn được bảo vệ khác: những cái đó để bạn quyết; ở `manual`, bạn duyệt từng lần merge. Bức tranh đầy đủ, theo từng giai đoạn và so với hướng dẫn của Anthropic: [docs/ai-native-sdlc.vi.md](ai-native-sdlc.vi.md).

## Phần nào đọc ở đâu

| Bạn muốn biết về | Đọc |
|---|---|
| Mọi skill gọi được bằng tên, và các cổng CI | [vibemaestro-sdlc: skill](../plugins/vibemaestro-sdlc/README.vi.md#skill), [cổng](../plugins/vibemaestro-sdlc/README.vi.md#cổng-gate) |
| Luật của riêng bạn, và cách luật của kit tới phiên khi nó sửa file hay chạy lệnh | [Luật và cách hook giao luật](../plugins/vibemaestro-sdlc/README.vi.md#luật-và-cách-hook-giao-luật) |
| Merge, xoá và các lần ghi khác ra ngoài phiên: hai chế độ, ở `auto` việc nào vẫn hỏi bạn, phần canh giữ file cài đặt | [BatonRun](../plugins/vibemaestro-sdlc/README.vi.md#batonrun), [chuẩn đầy đủ](../plugins/vibemaestro-sdlc/docs/batonrun.vi.md) |
| Việc không phải phần mềm: thư mục không có git, một cuốn sổ, một bản lưu ngầm sau mỗi lượt | [Chế độ đời thường](../plugins/vibemaestro-sdlc/README.vi.md#chế-độ-đời-thường) |
| Điều gì còn lại khi một phiên dài bị nén, và `/matrix` để xem nó | [vibemaestro-brain](../plugins/vibemaestro-brain/README.vi.md) |
| Cũng luồng này, theo từng giai đoạn, đặt cạnh hướng dẫn của Anthropic | [SDLC AI-native](ai-native-sdlc.vi.md) |

## Hỏi đáp

### Tôi vẫn phải tự viết git flow à?

Không. Quy trình ở trên là thứ kit giao sẵn. Bạn có thể thêm luật của riêng mình vào `.vibemaestro/rules/`: hook giao chúng như luật của kit, và một luật trùng tên với luật của kit sẽ thay nó.

### Duyệt spec có chặn code không?

Duyệt spec và review là luật phiên làm theo, không phải khoá. Hook fail-open: lỗi không bao giờ chặn việc của bạn. Thứ chặn thật: merge có bảo vệ, chữ ký trên baton, settings guard và, nếu bạn cài, các cổng CI.

### Nó có tự merge hay xoá mà không hỏi tôi không?

Cái đó bạn chọn. Ở `auto`, Claude xếp loại từng run, và một phép kiểm bắt các lỗi thường gặp. Run thường, chẳng hạn merge một pull request có mọi check đều xanh, thì nó tự duyệt; run nó xếp vào loại xoá hẳn một thứ thì nó hỏi bạn trước. Ở `manual`, cũng là chế độ có sẵn cho tới khi bạn chọn, bạn duyệt mọi run. Ở cả hai chế độ, phiên viết thay đổi không tự merge thay đổi đó. Đọc đủ về hai chế độ: [BatonRun](../plugins/vibemaestro-sdlc/README.vi.md#batonrun).

### Có tốn hơn không?

Có. Quy trình là thêm lượt: một spec, một lần duyệt, bằng chứng, một lần review. Ở kịch bản quy trình git, một lượt kit tốn khoảng 6,6 lần một lượt thuần. Ở bàn giao khoảng 1,5 lần; ở kịch bản an toàn, ít hơn. Xem từng đợt đo: [nghiên cứu giá trị kit](research/kit-value.vi.md).

### Tôi có cần GitHub không?

Với luồng developer, `gh` và một repo GitHub cho bạn issue theo dõi và pull request; không có remote thì intake vẫn ghi intent và branch, bỏ qua issue. Chế độ đời thường không cần GitHub và không cần biết git.

### Nó có gửi gì về tôi không?

Không. Lời nhắc cập nhật đọc tag của repo public tối đa một lần mỗi ngày, không token. Tắt nó bằng `VIBEMAESTRO_NO_UPDATE_CHECK=1`. Khi một phần của chính bộ kit hỏng, Claude có thể đề nghị báo lỗi một lần: bạn đọc bản báo, và chỉ bạn mới gửi được. Xem [Khi chính bộ kit hỏng](../plugins/vibemaestro-sdlc/README.vi.md#khi-chính-bộ-kit-hỏng).

## Dùng được cả khi không có kit

Ba luật của kit, dán thẳng vào `CLAUDE.md` của bạn. Văn bản luật giữ tiếng Anh như trong kit.

<details>
<summary><b>Brief là hợp đồng</b>: cho việc giao cho subagent</summary>

```markdown
- Your brief is your contract. Outside it, stop and say so in your reply; do not decide for the person.
- Evidence, not claims. Run the command that proves your change on its final version; report the command, its exit code and its real output.
- Check the instrument. An all-yes or all-no result: suspect the command first. A number needs a sure-positive control.
- Root cause before a fix. Reproduce, read the failing path, name the cause.
```

Bản đầy đủ: [subagent-core.md](../plugins/vibemaestro-sdlc/templates/subagent-core.md)
</details>

<details>
<summary><b>Một con số chưa phải câu trả lời</b>: biết lệnh đã trả lời câu hỏi nào</summary>

```markdown
- `gh pr list`, `gh issue list` return the first page only (`--limit` defaults to 30): pass `--limit` above the count you expect.
- `git log A..B` is empty once B is merged into A: for a merged PR's commits use `gh pr view <n> --json commits`.
- `grep -c <string>` counts lines holding that exact string, not the concept: first run it on one case that is certainly positive.
- A count with no control is unchecked: say so.
```

Bản đầy đủ: [measurement-commands.instructions.md](../plugins/vibemaestro-sdlc/rules/measurement-commands.instructions.md)
</details>

<details>
<summary><b>Test gọi tên lỗi nó bắt</b>: test xanh trên code hỏng bị đọc như bằng chứng</summary>

```markdown
- Each test names the break it catches, in its name or message: "an empty list is refused with rc 65", not "works".
- Expected values are literal: a value computed by the code under test agrees with the bug.
- At least one refusal case per rule: the empty, the hostile, the oversized, the one that fails half way.
- A new test is red before the change and green after it; never revert or mutate the fix to see red.
```

Bản đầy đủ: [test-quality.instructions.md](../plugins/vibemaestro-sdlc/rules/test-quality.instructions.md)
</details>
