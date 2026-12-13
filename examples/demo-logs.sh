#!/usr/bin/env bash
# The offline helper tools end to end with invented data: gwt-books, gwt-ledger, gwt-queue,
# gwt-coverage, gwt-clues, gwt-noise, gwt-sponsors, gwt-vocab and gwt-doubts. Each `expect` line is one
# command with the exit code it must end with, and the grep after it checks the key line of
# its output, so a tool whose CLI or output shape changes breaks this script before it breaks
# an agent's night. Every name, place and ark below is invented.
set -euo pipefail
unset GWT_LEDGER_DIR
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
out=$(mktemp)
trap 'rm -rf "$tmp" "$out"' EXIT

expect() {
  local want=$1 got=0
  shift
  printf '\n$ %s\n' "$*"
  "$@" >"$out" 2>&1 || got=$?
  cat "$out"
  if [ "$got" != "$want" ]; then
    printf 'demo-logs: expected exit %s, got %s\n' "$want" "$got" >&2
    exit 1
  fi
}

must() { # must <what was looked for>: the last command's output holds it
  grep -q "$1" "$out" || { printf 'demo-logs: the output does not show %s\n' "$1" >&2; exit 1; }
}

# gwt-books: landmarks in a register, the next image to open, the per-view index
expect 0 books/gwt-books --log "$tmp/libros.tsv" add --book "Villazul baptisms 1793-1810" --image 100 --date 1795 --acts "3 baptisms" --priest "curate Example"
expect 0 books/gwt-books --log "$tmp/libros.tsv" add --book "Villazul baptisms 1793-1810" --image 200 --date 1808
expect 0 books/gwt-books --log "$tmp/libros.tsv" next --book "Villazul baptisms 1793-1810" --target 1800 --total 300
must 'open image '
expect 0 books/gwt-books --log "$tmp/libros.tsv" show --book "Villazul baptisms 1793-1810"
must 'acts: 3 baptisms'
must 'priest: curate Example'
expect 0 books/gwt-books --log "$tmp/libros.tsv" status --book "Villazul baptisms 1793-1810"
must '2 landmarks'
expect 0 books/gwt-books --log "$tmp/libros.tsv" export --book "Villazul baptisms 1793-1810"
must 'priest'

# gwt-ledger: a search recorded once is not paid for twice
expect 0 ledger/gwt-ledger --ledger "$tmp/ledger.tsv" add --person I9001 --label "Ana Zorvalo" --source genae --query "Ana Zorvalo 1851" --result none --control-ok DEMO1
expect 0 ledger/gwt-ledger --ledger "$tmp/ledger.tsv" check --person I9001 --source genae
must 'genae'

# gwt-queue: a lane claims a task and finishes it
expect 0 queue/gwt-queue --queue "$tmp/cola.tsv" add --person I9001 --label "Ana Zorvalo" --kind search --source genae --query "Ana Zorvalo 1851"
expect 0 queue/gwt-queue --queue "$tmp/cola.tsv" claim --lane noche
task=$(tail -1 "$out")
task_id=$(printf '%s' "$task" | cut -f1)
task_token=$(printf '%s' "$task" | cut -f17)
expect 0 queue/gwt-queue --queue "$tmp/cola.tsv" done --id "$task_id" --token "$task_token" --result none
expect 1 queue/gwt-queue --queue "$tmp/cola.tsv" claim --lane noche

# gwt-coverage: an image range read is written before moving on
expect 0 novelty/gwt-coverage add --file "$tmp/cobertura.tsv" --branch main --book "Villazul baptisms 1793-1810" --ark "ark:/00000/example" --images 69 --years 1794 --place Villazul --result finding --agent demo
expect 0 novelty/gwt-coverage seen --file "$tmp/cobertura.tsv" --book "Villazul"
must 'Villazul baptisms 1793-1810'

# gwt-clues: a clue is registered and tallied
expect 0 novelty/gwt-clues add --file "$tmp/indicios.tsv" --person "Ana Zorvalo x Pedro Quemada" --kind godfather --book "Villazul baptisms 1793-1810" --ark "ark:/00000/example" --image 69 --year 1794 --state clue --note "godfather of the third child" --agent demo
expect 0 novelty/gwt-clues tally --file "$tmp/indicios.tsv"
must 'Ana Zorvalo x Pedro Quemada'

# gwt-noise: a spelling near an anchor is worth a deep re-read, far from one it is noise
cat > "$tmp/rules.json" <<'JSON'
{"families": [{"name": "Zorvalo", "noise": ["Zorbalo"], "anchors": ["Villazul"]}],
 "distinct": [["Foxe", "Fox"]]}
JSON
expect 0 novelty/gwt-noise classify --rules "$tmp/rules.json" --surname Zorbalo --context "godfather, of Villazul"
must 'deep-read'
expect 0 novelty/gwt-noise classify --rules "$tmp/rules.json" --surname Zorbalo --context "no anchor here"
must 'noise'

# gwt-sponsors: the same godparents twice are a pattern (exit 1 means "a group to report")
printf 'child\tfather\tmother\tgodfather\tgodmother\tdate\tbook\timage\n' > "$tmp/actas.tsv"
printf 'hijo uno\tpadre A\tmadre B\tTio Example\tTia Example\t1794\tVillazul baptisms\t1\n' >> "$tmp/actas.tsv"
printf 'hijo dos\tpadre C\tmadre D\tTio Example\tTia Example\t1795\tVillazul baptisms\t2\n' >> "$tmp/actas.tsv"
expect 1 novelty/gwt-sponsors sponsors --rows "$tmp/actas.tsv"
must 'Tio Example'

# gwt-vocab: the word only one book uses is its vocabulary
printf 'libro\ttexto\n' > "$tmp/vocab.tsv"
printf 'Libro A\talhaja alhaja alhaja alhaja alhaja nacio en 1793\n' >> "$tmp/vocab.tsv"
printf 'Libro B\tbaptized marie daughter of sample and sample\n' >> "$tmp/vocab.tsv"
expect 0 novelty/gwt-vocab --rows "$tmp/vocab.tsv"
must 'alhaja'

# gwt-doubts: a view with marked words gets a reading sheet, a clean view gets none
printf 'vista\tfecha\ttexto\n' > "$tmp/lecturas.tsv"
printf '0042\t12 mars 1793\tbautice a Maria alh_ja zorvalo hija de luis\n' >> "$tmp/lecturas.tsv"
printf '0043\t1 avril 1793\tbautice a Juan zorvalo hijo de luis\n' >> "$tmp/lecturas.tsv"
expect 0 novelty/gwt-doubts --rows "$tmp/lecturas.tsv" --outdir "$tmp/review"
must '0042'
[ -f "$tmp/review/0042.txt" ] || { echo 'demo-logs: the view with a doubt got no sheet' >&2; exit 1; }
[ ! -f "$tmp/review/0043.txt" ] || { echo 'demo-logs: a clean view got a sheet' >&2; exit 1; }

printf '\ndemo-logs: every helper tool ran end to end with invented data\n'
