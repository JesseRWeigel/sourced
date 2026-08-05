#!/usr/bin/env bash
# Proof that this linter does what its README says.
#
# THE SABOTAGE RULE. Each sabotage must clear three gates in order: it APPLIED and the file
# changed, it CHANGED THE MEASURED OUTPUT over the corpus, and only then, a check CAUGHT it. A
# sabotage that applies and changes nothing is reported as proving nothing and fails the build.
#
# Deterministic and offline. No model is in the loop for anything measured here.

set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 1
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

DOCS=(corpus/good.md corpus/bad.md corpus/mixed.md corpus/sparse.md)
MAN=corpus/manifest.json

pass=0; fail=0
ok()  { printf '  ok    %s\n' "$1"; pass=$((pass+1)); }
bad() { printf '  FAIL  %s\n' "$1"; fail=$((fail+1)); }
hdr() { printf '\n%s\n' "$1"; }

echo "sourced verification"
echo "python: $(python3 --version 2>&1)"

hdr "1. the unit suite"
if python3 -m unittest discover -s tests >"$TMP/unit.log" 2>&1; then
  ok "$(grep -oE 'Ran [0-9]+ tests' "$TMP/unit.log" | head -1) passed"
else bad "the unit suite failed"; tail -30 "$TMP/unit.log" | sed 's/^/        /'; fi

hdr "2. the gate runs over the corpus and its exit code means something"
python3 -m sourced "${DOCS[@]}" --manifest "$MAN" --json >"$TMP/base.json" 2>/dev/null
rc=$?
python3 -m sourced corpus/good.md --manifest "$MAN" >/dev/null 2>&1; goodrc=$?
python3 -m sourced corpus/bad.md --manifest "$MAN" >/dev/null 2>&1; badrc=$?
printf '        a sourced draft exits %s, an unsourced one exits %s\n' "$goodrc" "$badrc"
if [ "$goodrc" -eq 0 ] && [ "$badrc" -eq 1 ]; then
  ok "the exit code distinguishes a passing draft from a failing one"
else bad "the exit code does not work as a build gate"; fi
python3 -c "import json;d=json.load(open('$TMP/base.json'));
print('        ' + ' | '.join(f\"{x['path'].split('/')[-1]} cov {x['coverage']:.0%} claims {x['claims']} den {x['density']:.2f}\" for x in d))"

hdr "3. an independent checker rechecks every verdict"
if python3 scripts/check_independent.py "$TMP/base.json" "${DOCS[@]}" >"$TMP/ind.log" 2>&1; then
  sed 's/^/        /' "$TMP/ind.log"; ok "every verdict survives an independent recheck"
else bad "the independent checker disagrees"; sed 's/^/        /' "$TMP/ind.log"; fi

if python3 scripts/check_imports.py scripts/check_independent.py sourced >"$TMP/imp.log" 2>&1; then
  sed 's/^/        /' "$TMP/imp.log"; ok "the checker's import graph never reaches the package"
else bad "the independent checker is not independent"; sed 's/^/        /' "$TMP/imp.log"; fi

hdr "4. the corpus actually exercises the rules"
python3 - "$TMP/base.json" >"$TMP/sharp.log" 2>&1 <<'PY'
import json, sys
docs = json.load(open(sys.argv[1]))
problems = []
kinds = {a["kind"] for d in docs for a in d["unresolved_anchors"]}
sigs = {s for d in docs for c in d["unsourced_claims"] for s in c["signals"]}
if not any(d["passed"] for d in docs): problems.append("no document passes")
if not any(not d["passed"] for d in docs): problems.append("no document fails")
if not any(0 < d["coverage"] < 1 for d in docs):
    problems.append("no document has partial coverage, so only the extremes are tested")
for want in ("footnote", "inline"):
    if want not in kinds: problems.append(f"no {want} anchor ever fails to resolve")
if len(sigs) < 3:
    problems.append(f"only {len(sigs)} claim signals appear in the corpus")
counts = {d["claims"] for d in docs}
if len(counts) < 2: problems.append("every document has the same claim count")
if not any(d["density"] < d["min_density"] for d in docs):
    problems.append("no document falls below the density floor, so removing the floor would "
                    "change nothing and the sabotage that targets it proves nothing")
if not any(d["coverage"] >= 1.0 and d["claims"] == 0 for d in docs):
    problems.append("no document has full coverage with zero claims, which is the case the "
                    "density floor exists to catch")
print(f"        {len(docs)} documents, unresolved kinds {sorted(kinds)}, "
      f"{len(sigs)} distinct claim signals")
for p in problems: print("        " + p)
sys.exit(1 if problems else 0)
PY
if [ $? -eq 0 ]; then sed 's/^/  /' "$TMP/sharp.log"; ok "the corpus is decisive"
else bad "the corpus does not exercise the rules"; sed 's/^/  /' "$TMP/sharp.log"; fi

hdr "5. coverage cannot be raised by deleting citations"
# The property the whole tool rests on. If removing sources changed the claim count, an author
# could reach full coverage by citing less, and the number would be measuring itself.
python3 - >"$TMP/game.log" 2>&1 <<'PY'
import os, re, sys
sys.path.insert(0, os.getcwd())
from sourced import claims
problems = []
for path in ("corpus/good.md", "corpus/mixed.md"):
    text = open(path, encoding="utf-8").read()
    stripped = re.sub(r"^\[\^[^\]]+\]:.*$", "", text, flags=re.M)
    stripped = re.sub(r"\[\^[^\]]+\]", "", stripped)
    stripped = re.sub(r"\{cite:[^}]+\}", "", stripped)
    stripped = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", stripped)
    a, b = len(claims.extract(text)), len(claims.extract(stripped))
    print(f"        {path}: {a} claims cited, {b} claims with every source removed")
    if a != b:
        problems.append(f"{path}: the claim count changed from {a} to {b} when sources were "
                        f"removed, so coverage can be raised by deleting citations")
sys.exit(1 if problems else 0)
PY
if [ $? -eq 0 ]; then sed 's/^/  /' "$TMP/game.log"
  ok "the claim count is unchanged when every source is deleted"
else bad "coverage can be gamed"; sed 's/^/  /' "$TMP/game.log"; fi

hdr "6. the page carries no external subresource"
python3 - >"$TMP/page.log" 2>&1 <<'PY'
import json, os, re, sys
sys.path.insert(0, os.getcwd())
from sourced.report import lint, render
man = json.load(open("corpus/manifest.json"))
vs = [lint(p, open(p, encoding="utf-8").read(), man)
      for p in ("corpus/good.md", "corpus/bad.md", "corpus/mixed.md")]
page = render(vs)
bad = []
for url in re.findall(r'src\s*=\s*["\']([^"\']+)', page, re.I):
    if url.startswith(("http://", "https://", "//")): bad.append("src " + url)
for tag in re.findall(r"<link[^>]*>", page, re.I):
    m = re.search(r'href\s*=\s*["\']([^"\']+)', tag, re.I)
    if m and m.group(1).startswith(("http", "//")): bad.append("link " + m.group(1))
if re.search(r"<script", page, re.I): bad.append("a script tag")
if "density" not in page: bad.append("the page shows coverage without density")
print(f"        {len(page):,} bytes, density shown beside coverage")
for b in bad: print("        " + b)
sys.exit(1 if bad else 0)
PY
if [ $? -eq 0 ]; then sed 's/^/  /' "$TMP/page.log"; ok "the page is self contained"
else bad "the page has a problem"; sed 's/^/  /' "$TMP/page.log"; fi

hdr "7. sabotage: break it on purpose and watch a check fail"
echo "        each must APPLY, then CHANGE the measured output, then be CAUGHT"

attack() {
  local name="$1" file="$2" old="$3" new="$4"
  local dir="$TMP/attack-$name"
  rm -rf "$dir"; mkdir -p "$dir"
  tar -cf - --exclude=.git --exclude=__pycache__ -C "$ROOT" . 2>/dev/null | tar -xf - -C "$dir"

  if ! python3 scripts/patch.py "$dir/$file" "$old" "$new" >"$TMP/ap-$name.log" 2>&1; then
    bad "sabotage \"$name\" did not apply, so it proves nothing"
    sed 's/^/        /' "$TMP/ap-$name.log"; return
  fi

  if ! ( cd "$dir" && python3 -m sourced "${DOCS[@]}" --manifest "$MAN" --json ) \
       >"$dir/out.json" 2>/dev/null && [ ! -s "$dir/out.json" ]; then
    ok "sabotage \"$name\" is caught (the linter no longer runs)"; return
  fi
  if cmp -s "$dir/out.json" "$TMP/base.json"; then
    bad "sabotage \"$name\" applied but changed no output, so it proves nothing"; return
  fi

  local urc irc
  ( cd "$dir" && python3 -m unittest discover -s tests ) >"$TMP/u-$name.log" 2>&1; urc=$?
  ( cd "$dir" && python3 scripts/check_independent.py "$dir/out.json" "${DOCS[@]}" ) \
      >"$TMP/i-$name.log" 2>&1; irc=$?
  printf '        %-28s unit %s, independent %s\n' "$name" "$urc" "$irc"
  if [ "$urc" -ne 0 ] || [ "$irc" -ne 0 ]; then ok "sabotage \"$name\" is caught"
  else bad "sabotage \"$name\" changed the output and nothing noticed"; fi
}

attack "unresolved-anchors-count" "sourced/claims.py" \
  "    resolved = sorted((a for a in anchors if a.resolved), key=lambda a: a.span[0])" \
  "    resolved = sorted(anchors, key=lambda a: a.span[0])"

attack "heading-swallows-the-claim" "sourced/claims.py" \
  "        boundary = (not stripped) or bool(BLOCK_LINE.match(line))" \
  "        boundary = not stripped"

attack "footnote-definitions-become-claims" "sourced/claims.py" \
  'BLOCK_LINE = re.compile(r"^\s*(#{1,6}\s|\[\^[^\]\s]+\]:|\[[^\]^][^\]]*\]:\s*\S+$|\||[-*+=]{3,}\s*$)")' \
  'BLOCK_LINE = re.compile(r"^\s*(#{1,6}\s|\||[-*+=]{3,}\s*$)")'

attack "density-floor-removed" "sourced/report.py" \
  "    if density < min_density:" \
  "    if False:"

attack "self-links-count-as-sources" "sourced/anchors.py" \
  '        return True, "an in-document heading link, which is navigation rather than a source"' \
  '        return False, ""'

attack "own-site-counts-as-a-source" "sourced/anchors.py" \
  '    if own_host and re.match(rf"https?://(www\.)?{re.escape(own_host)}(/|$)", t, re.I):' \
  "    if False:"

attack "missing-footnote-resolves-anyway" "sourced/anchors.py" \
  '            return fail(f"footnote [^{anchor.key}] is referenced but never defined")' \
  '            return ok("")'

attack "code-blocks-count-as-citations" "sourced/anchors.py" \
  "    return INLINE_CODE.sub(blank, FENCE.sub(blank, text))" \
  "    return text"

attack "coverage-is-not-a-fraction" "sourced/report.py" \
  "    coverage = (sum(1 for c in found if c.sourced) / len(found)) if found else 1.0" \
  "    coverage = 1.0 if found else 1.0"

hdr "8. nothing private is committed"
if git -C "$ROOT" rev-parse --git-dir >/dev/null 2>&1; then
  hits=$(git -C "$ROOT" grep -InE "/home/[a-z][a-z0-9_-]*|/Users/[a-z][a-z0-9_-]*" -- . 2>/dev/null \
         | grep -v '^scripts/verify.sh' || true)
  if [ -z "$hits" ]; then ok "no tracked file contains a home directory path"
  else bad "a home directory path is committed"; printf '%s\n' "$hits" | head -5 | sed 's/^/        /'; fi
else
  bad "not a git repository"
fi

echo
printf '%d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ] || { echo "VERIFY FAILED"; exit 1; }
echo "VERIFY OK"
