#!/bin/bash
# =============================================================================
# Plugin vibemaestro-sdlc — thành phần nạp được: skill + hook qua CLI `claude plugin`
# =============================================================================
# Chạy: bash tests/test-thanh-phan.sh
#       PLUGIN_REQUIRE_CLAUDE=1 bash …   # thiếu `claude` thì ĐỎ (mặc định: SKIP kêu to)
#
# Phần tĩnh: mỗi skills/<tên>/SKILL.md có frontmatter name khớp thư mục, description kiểu "Use when:", và mọi
# đường script trong skill trỏ tới file CÓ THẬT của plugin; không frontmatter skill/agent/command, không name/description manifest
# nào của mọi plugin marketplace liệt kê chứa thẻ dạng XML (phần 1b). Phần CLI (không cần login/model; CLAUDE_CONFIG_DIR +
# HOME tạm, nguồn chép sang thư mục tạm): `validate` plugin + marketplace xanh, cài từ marketplace cục bộ, `details`
# liệt kê đủ hook + tám skill.
# =============================================================================
set -uo pipefail
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SRC_ROOT=$(CDPATH= cd -- "$HERE/.." && pwd)
# shellcheck source=fixtures/lib.sh
. "$HERE/fixtures/lib.sh"

PLUGIN="$SRC_ROOT/plugins/vibemaestro-sdlc"
TMP=$(mktemp -d); TMP=$(cd "$TMP" && pwd -P)
trap 'rm -rf "$TMP"' EXIT
clean_env "$TMP"
H0=$(tree_hash "$SRC_ROOT" 2>/dev/null)
SKILLS="init-kb intake brainstorm spec plan ship install-gates batonrun bootstrap coordinator-bootstrap release local-parallel owner-sign design-review blind-grading kit-feedback"

echo "== phần 1: skill có mặt, đúng khuôn =="
for s in $SKILLS; do
  F="$PLUGIN/skills/$s/SKILL.md"
  [ -f "$F" ] && ok "skills/$s/SKILL.md có mặt" || { bad "thiếu skills/$s/SKILL.md"; continue; }
  eq "$(sed -n 1p "$F")" '---' "skills/$s: mở đầu bằng frontmatter"
  eq "$(sed -n 2p "$F")" "name: $s" "skills/$s: name khớp tên thư mục"
  has "$(sed -n 3p "$F")" 'description: "Use when:' "skills/$s: description 'Use when:'"
  c=4; [ "$(sed -n 4p "$F")" = 'disable-model-invocation: true' ] && c=5   # một skill chỉ người dùng gọi: thêm đúng dòng đó
  eq "$(sed -n ${c}p "$F")" '---' "skills/$s: frontmatter đóng ở dòng $c"
done
mkdir -p "$TMP/sk"; printf 'x\n' > "$TMP/sk/f"
eq "$(sed -n 2p "$TMP/sk/f")" '' "đối chứng dụng cụ: sed -n 2p trên file một dòng trả rỗng (assert 'name:' có thể đỏ)"
eq "$(ls "$PLUGIN/skills" | wc -l | tr -d ' ')" 17 "đúng mười bảy thư mục skill (không skill lạ; coordinator-bootstrap là tên cũ của bootstrap)"
for s in $SKILLS; do
  for ref in $(grep -oE '\$\{CLAUDE_PLUGIN_ROOT\}/[A-Za-z0-9_./-]+' "$PLUGIN/skills/$s/SKILL.md" 2>/dev/null | sed 's|^\${CLAUDE_PLUGIN_ROOT}/||' | sort -u); do
    [ -f "$PLUGIN/$ref" ] && ok "skills/$s: \${CLAUDE_PLUGIN_ROOT}/$ref là file có thật" || bad "skills/$s trỏ tới \${CLAUDE_PLUGIN_ROOT}/$ref — KHÔNG có file"
  done
done
printf 'x ${CLAUDE_PLUGIN_ROOT}/scripts/khong-co.py y\n' | grep -oE '\$\{CLAUDE_PLUGIN_ROOT\}/[A-Za-z0-9_./-]+' | sed 's|^\${CLAUDE_PLUGIN_ROOT}/||' | { read -r r; [ ! -f "$PLUGIN/$r" ] && ok "đối chứng dụng cụ: ref tới file không tồn tại bị bắt" || bad "dụng cụ không bắt ref chết"; }
N=$(cat "$PLUGIN"/skills/*/SKILL.md 2>/dev/null | grep -c '\${CLAUDE_PLUGIN_ROOT}/scripts/'); [ "$N" -gt 0 ] && ok "skill dùng \${CLAUDE_PLUGIN_ROOT}/scripts/… ($N chỗ)" || bad "skill không trỏ script nào của plugin"
eq "$(find "$PLUGIN" -type l | wc -l | tr -d " ")" 0 "không symlink nào trong plugin"

echo "== phần 1b: frontmatter không chứa thẻ dạng XML (kho plugin của tổ chức từ chối 'description cannot contain XML tags') =="
# tag_files <gốc repo> — mỗi plugin marketplace liệt kê: mọi dòng frontmatter của skills/*/SKILL.md, agents/*.md, commands/**/*.md,
# và name/description của plugin.json và marketplace; in đường dẫn (tương đối với gốc) của file có thẻ: `<` + chữ cái hoặc `/`, rồi `>`
tag_files() {
  python3 -I -B - "$1" <<'PY'
import glob, json, os, re, sys
root = sys.argv[1]
TAG = re.compile(r"<[A-Za-z/][^>]*>")
hits = set()
def front(path):
    lines = open(path, encoding="utf-8-sig").read().split("\n")
    if lines[0].strip() != "---":
        return []
    for i, line in enumerate(lines[1:], 1):
        if line.strip() == "---":
            return lines[1:i]
    return lines[1:]   # frontmatter không đóng: coi cả file là frontmatter
def check_json(path, entries):
    for e in entries:
        if any(TAG.search(str(e.get(k, ""))) for k in ("name", "description")):
            hits.add(os.path.relpath(path, root))
mp_path = os.path.join(root, ".claude-plugin/marketplace.json")
mp = json.load(open(mp_path, encoding="utf-8"))
check_json(mp_path, [mp] + mp["plugins"])
for p in mp["plugins"]:
    src = p["source"]
    if not (isinstance(src, str) and src.startswith("./") and os.path.isdir(os.path.join(root, src))):
        sys.exit("tag_files: plugin %s: source %r is not a directory of this tree, cannot read it" % (p.get("name"), src))
    base = os.path.normpath(os.path.join(root, src))
    man = os.path.join(base, ".claude-plugin/plugin.json")
    if os.path.isfile(man):
        check_json(man, [json.load(open(man, encoding="utf-8"))])
    for pat in ("skills/*/SKILL.md", "agents/*.md", "commands/**/*.md"):
        for f in glob.glob(os.path.join(base, pat), recursive=True):
            if any(TAG.search(l) for l in front(f)):
                hits.add(os.path.relpath(f, root))
print("\n".join(sorted(hits)))
PY
}
O=$(tag_files "$SRC_ROOT"); rc=$?
eq "$rc" 0 "tag_files đọc hết cây xuất bản: rc 0 (lỗi giữa chừng không được thành 'không thẻ')"
eq "$O" "" "không frontmatter skill/agent/command, không name/description manifest nào của plugin xuất bản chứa thẻ dạng XML"
# đối chứng dụng cụ: một cây dựng sẵn — thẻ trong description, thẻ đóng của agent, thẻ trong argument-hint của command và trong
# description của manifest thì báo; thẻ chỉ ở thân, `->`, `a < b`, `<1>` thì không
TG="$TMP/tags"; mkdir -p "$TG/.claude-plugin" "$TG/p/a/.claude-plugin" "$TG/p/a/skills/bad" "$TG/p/a/skills/ok" "$TG/p/a/agents" "$TG/p/a/commands/sub" "$TG/p/b/skills/s"
printf '{"name":"m","description":"a -> b","plugins":[{"name":"a","source":"./p/a","description":"x"},{"name":"b","source":"./p/b","description":"y"}]}\n' > "$TG/.claude-plugin/marketplace.json"
printf '{"name":"a","description":"a < b"}\n' > "$TG/p/a/.claude-plugin/plugin.json"
printf -- '---\nname: bad\ndescription: "write kb/intent/<date>-<slug>.md"\n---\n' > "$TG/p/a/skills/bad/SKILL.md"
printf -- '---\nname: ok\ndescription: "intent -> spec, a < b, <1> step"\n---\n\nkb/intent/<date>-<slug>.md\n' > "$TG/p/a/skills/ok/SKILL.md"
printf -- '---\nname: r\ndescription: "ends </b> here"\n---\n' > "$TG/p/a/agents/r.md"
printf -- '---\ndescription: "plain"\nargument-hint: "<issue>"\n---\n' > "$TG/p/a/commands/sub/c.md"
printf -- '---\nname: s\ndescription: "plain"\n---\n' > "$TG/p/b/skills/s/SKILL.md"
eq "$(capped tag_files "$TG")" "p/a/agents/r.md
p/a/commands/sub/c.md
p/a/skills/bad/SKILL.md" "đối chứng: thẻ trong description skill, thẻ đóng agent, thẻ trong argument-hint command thì báo; thân, '->', 'a < b', '<1>', plugin không có agents/commands thì không"
printf '{"name":"b","description":"see <b>bold</b>"}\n' > "$TG/p/a/.claude-plugin/plugin.json"   # not a break: dựng đầu vào xấu cho ca âm
printf -- '\357\273\277---\nname: <s>\ndescription: "plain"\n---\n' > "$TG/p/b/skills/s/SKILL.md"   # not a break: BOM + thẻ trong name
eq "$(capped tag_files "$TG")" "p/a/.claude-plugin/plugin.json
p/a/agents/r.md
p/a/commands/sub/c.md
p/a/skills/bad/SKILL.md
p/b/skills/s/SKILL.md" "đối chứng: thẻ trong description của plugin.json, thẻ trong name của skill có BOM thì báo"
printf '{"name":"m","plugins":[{"name":"g","source":{"source":"github","repo":"o/r"}}]}\n' > "$TG/.claude-plugin/marketplace.json"   # not a break: nguồn không đọc được
O=$(capped tag_files "$TG" 2>&1); rc=$?
[ "$rc" != 0 ] && ok "đối chứng: plugin có source không phải thư mục của cây → rc $rc, không im lặng xanh" || bad "source không đọc được mà rc 0"
has "$O" "plugin g: source" "đối chứng: lỗi nêu tên plugin có source không đọc được"

echo "== phần 2: CLI claude plugin (offline, không model) =="
if ! command -v claude >/dev/null 2>&1; then
  if [ "${PLUGIN_REQUIRE_CLAUDE:-}" = 1 ]; then bad "không có 'claude' mà PLUGIN_REQUIRE_CLAUDE=1"; else
    echo "  SKIP *** thiếu 'claude' trên máy này — phần 2 KHÔNG chạy ***"; fi
  summary; exit $?
fi
export CLAUDE_CONFIG_DIR="$TMP/cfg"; mkdir -p "$CLAUDE_CONFIG_DIR"
cl() { claude "$@" 2>&1; }
CP="$TMP/repo"; mkdir -p "$CP"; (cd "$SRC_ROOT" && tar --exclude=.git -cf - .) | tar -x -C "$CP"; find "$CP" -name __pycache__ -prune -exec rm -rf {} +
O=$(cl plugin validate "$CP/plugins/vibemaestro-sdlc"); rc=$?
eq "$rc" 0 "validate plugin (có skills/): rc 0"; has "$O" 'Validation passed' "validate plugin: passed"; empty "$(printf '%s\n' "$O" | grep '❯' | grep -v 'No version specified')" "validate plugin: no warning but the missing version (no version in private)"
O=$(cl plugin validate "$CP"); rc=$?
eq "$rc" 0 "validate marketplace: rc 0"; has "$O" 'Validation passed' "validate marketplace: passed"; empty "$(printf '%s\n' "$O" | grep '❯' | grep -v 'No version specified')" "validate marketplace: no warning but the missing versions"
# đối chứng: skill sai khuôn thì validate phải bắt được (nếu không, 'xanh' ở trên vô nghĩa)
BADP="$TMP/bad"; cp -r "$CP/plugins/vibemaestro-sdlc" "$BADP"; printf -- '---\nname: [hỏng\n---\n' > "$BADP/skills/intake/SKILL.md"
O=$(cl plugin validate "$BADP"); rc=$?
if [ "$rc" != 0 ] || printf '%s' "$O" | grep -q 'arning'; then ok "đối chứng: SKILL.md frontmatter hỏng → validate đỏ hoặc cảnh báo (rc $rc)"; else bad "validate không nhìn skill: frontmatter hỏng mà rc 0, không cảnh báo"; fi

cl plugin marketplace add "$CP" >/dev/null; rc=$?; eq "$rc" 0 "marketplace add <thư mục>: rc 0"
NAME=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["name"])' "$CP/.claude-plugin/marketplace.json")
O=$(cl plugin install "vibemaestro-sdlc@$NAME"); rc=$?
eq "$rc" 0 "install từ marketplace cục bộ: rc 0"; has "$O" 'Successfully installed' "install: thành công"
O=$(cl plugin details "vibemaestro-sdlc@$NAME")
has "$O" 'Skills (17)' "details: 17 skill"
A=$(printf '%s\n' "$O" | grep -F 'Agents (3)')   # the CLI lists agents in directory order, not sorted
has "$A" researcher "details: three agents, researcher"; has "$A" design-reviewer "details: three agents, design-reviewer"; has "$A" blind-grader "details: three agents, blind-grader"
has "$O" 'Hooks (5)' "details: hook SessionStart + SubagentStart + PreToolUse + UserPromptSubmit + Stop"
for s in $SKILLS; do has "$O" "$s" "details: liệt kê skill $s"; done
# đối chứng: bỏ một skill thì details đếm 11 (số 12 ở trên không phải cố định do CLI)
CP2="$TMP/repo2"; cp -r "$CP" "$CP2"; rm -rf "$CP2/plugins/vibemaestro-sdlc/skills/ship"
export CLAUDE_CONFIG_DIR="$TMP/cfg2"; mkdir -p "$CLAUDE_CONFIG_DIR"
cl plugin marketplace add "$CP2" >/dev/null; cl plugin install "vibemaestro-sdlc@$NAME" >/dev/null
O=$(cl plugin details "vibemaestro-sdlc@$NAME")
has "$O" 'Skills (16)' "đối chứng: bỏ skills/ship → details đếm 16 skill"
hasnt "$(printf '%s\n' "$O" | grep -F 'Skills (')" 'ship' "đối chứng: ship không còn trong dòng liệt kê skill"

eq "$(tree_hash "$SRC_ROOT")" "$H0" "G2: phần CLI không ghi vào cây repo (test chạy trên bản chép)"
echo; summary
