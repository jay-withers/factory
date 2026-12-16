#!/usr/bin/env bash
# Copies one app's secrets and blobs from the old Azure subscription to the new one.
# usage: copy-azure-app.sh <resource-group> "<SECRET ...>" "[container/blob ...]"
# Never replaces a value that differs. Prints names only.
set -euo pipefail
old=02d69b18-478e-4355-ba6e-3cac5585d1e9
new=cbe08b97-8479-463e-84f6-6035bf87b1c3
group=$1; read -ra secrets <<<"$2"; read -ra blobs <<<"${3:-}"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
problems=()

one() { # subscription, then "keyvault" or "storage account"
  local sub=$1 names; shift
  names="$(az "$@" list --resource-group "$group" --subscription "$sub" --query '[].name' -o tsv)"
  [[ -n "$names" && "$names" != *$'\n'* ]] || { echo "error: expected one '$*' in $group ($sub), found: ${names:-none}" >&2; exit 1; }
  echo "$names"
}
old_vault="$(one $old keyvault)"; new_vault="$(one $new keyvault)"
echo "secrets: $old_vault -> $new_vault"
held_old="$(az keyvault secret list --vault-name "$old_vault" --subscription $old --query '[].name' -o tsv)"
held_new="$(az keyvault secret list --vault-name "$new_vault" --subscription $new --query '[].name' -o tsv)"
get() { az keyvault secret show --vault-name "$1" --subscription "$2" --name "$3" -o json | jq -j .value && printf x; }
for n in "${secrets[@]}"; do
  grep -qFx "$n" <<<"$held_old" || { problems+=("$n: not in the old vault"); continue; }
  value="$(get "$old_vault" $old "$n")"
  if grep -qFx "$n" <<<"$held_new"; then
    current="$(get "$new_vault" $new "$n")"
    if [[ "$current" == "$value" ]]; then echo "  $n: already copied"; else problems+=("$n: the new vault has a different value, left alone"); fi
    continue
  fi
  printf %s "${value%x}" | az keyvault secret set --vault-name "$new_vault" --subscription $new --name "$n" --file /dev/stdin -o none
  [[ "$(get "$new_vault" $new "$n")" == "$value" ]] || { problems+=("$n: copy does not match"); continue; }
  echo "  $n: copied"
done

if ((${#blobs[@]})); then
  old_acct="$(one $old storage account)"; new_acct="$(one $new storage account)"
  echo "data: $old_acct -> $new_acct"
  blob() { local verb=$1 sub=$2 acct=$3 path=$4; shift 4
    az storage blob "$verb" --auth-mode login --subscription "$sub" --account-name "$acct" --container-name "${path%%/*}" --name "${path#*/}" "$@"; }
  has() { [[ "$(blob exists "$1" "$2" "$3" --query exists -o tsv)" == true ]]; }
  down() { rm -f "$4"; blob download "$1" "$2" "$3" --file "$4" --no-progress -o none; }
  for b in "${blobs[@]}"; do
    has $old "$old_acct" "$b" || { problems+=("$b: not in the old account"); continue; }
    down $old "$old_acct" "$b" "$tmp/old"
    if has $new "$new_acct" "$b"; then
      down $new "$new_acct" "$b" "$tmp/new"
      if cmp -s "$tmp/old" "$tmp/new"; then echo "  $b: already copied"; else problems+=("$b: the new account has a different copy, left alone"); fi
      continue
    fi
    blob upload $new "$new_acct" "$b" --file "$tmp/old" --content-type application/json --no-progress -o none
    down $new "$new_acct" "$b" "$tmp/new"
    cmp -s "$tmp/old" "$tmp/new" || { problems+=("$b: copy does not match"); continue; }
    echo "  $b: copied and verified"
  done
fi
if ((${#problems[@]})); then echo "NOT FINISHED:"; printf '  %s\n' "${problems[@]}"; exit 1; fi
echo "done"
