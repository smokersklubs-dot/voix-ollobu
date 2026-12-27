#!/usr/bin/env bash
# Executed by the Windows launcher using the Bash included with Git for Windows.
set -euo pipefail
umask 077
case "$OSTYPE" in
  msys*|cygwin*) export PATH="/mingw64/bin:/clangarm64/bin:/mingw32/bin:/usr/bin:$PATH" ;;
esac
# Keep the caller's repository, remotes, hooks and helpers out of this operation.
for name in "${!GIT_@}"; do unset "$name"; done
unset GH_TOKEN GITHUB_TOKEN GH_ENTERPRISE_TOKEN GITHUB_ENTERPRISE_TOKEN GH_DEBUG GH_REPO
unset GH_CONFIG_DIR GH_API_VERSION BASH_ENV ENV CDPATH
export GH_HOST=github.com GH_PROMPT_DISABLED=1 GH_NO_UPDATE_NOTIFIER=1 GH_NO_EXTENSION_UPDATE_NOTIFIER=1
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_ATTR_NOSYSTEM=1
export GIT_ALLOW_PROTOCOL=file:https GIT_TERMINAL_PROMPT=0 GIT_ASKPASS=false
readonly branch=refs/heads/codex/voix-locale
readonly target=https://github.com/smokersklubs-dot/voix-ollobu.git

reject() {
  printf 'Arret. %s\n' "$1" >&2
  exit 1
}

# Query the active account and the canonical repository. A redirect, rename,
# transfer, missing permission or missing visibility must fail closed.
private_repo() {
  local user id
  user=$(gh api --hostname github.com user --jq '.login' 2>/dev/null) ||
    reject 'GitHub CLI doit deja etre connecte au compte proprietaire.'
  user=${user%$'\r'}
  [[ "$user" == smokersklubs-dot ]] || reject 'Le compte actif doit etre smokersklubs-dot.'
  id=$(gh api --hostname github.com repos/smokersklubs-dot/voix-ollobu --jq '
    select(.full_name == "smokersklubs-dot/voix-ollobu" and
      .owner.login == "smokersklubs-dot" and .name == "voix-ollobu" and
      .private == true and .visibility == "private" and
      .permissions.admin == true and .permissions.push == true and
      .archived == false and .disabled == false) | .id' 2>/dev/null) ||
    reject 'Le depot est inaccessible. Verifiez GitHub et vos droits.'
  id=${id%$'\r'}
  [[ "$id" =~ ^[1-9][0-9]*$ ]] ||
    reject 'Depot prive avec les droits du proprietaire non confirme. Verifiez les reglages dans Chrome.'
  printf '%s' "$id"
}

remote_git() {
  local -a config=(-c http.followRedirects=false -c http.sslVerify=true
    -c credential.helper= -c 'credential.helper=!gh auth git-credential')
  case "$(uname -s)" in MINGW*|MSYS*) config+=(-c http.sslBackend=schannel);; esac
  git "${config[@]}" "$@"
}

command -v git >/dev/null && command -v gh >/dev/null || reject 'Git et GitHub CLI sont requis.'
script_path=$0
case "$OSTYPE" in msys*|cygwin*) script_path=$(cygpath -u "$0");; esac
here=$(cd -- "$(dirname -- "$script_path")" && pwd -P)
source_dir="$here/../../historique"
bundle="$source_dir/voix-ollobu.bundle"
manifest="$bundle.sha256"
[[ -f "$bundle" && ! -L "$bundle" && -f "$manifest" && ! -L "$manifest" ]] ||
  reject "Extrayez toute l'archive. Bundle ou manifeste SHA-256 absent."
scratch=$(mktemp -d) || reject 'Dossier temporaire indisponible.'
scratch=$(cd -- "$scratch" && pwd -P)
cleanup() { cd / && rm -rf -- "$scratch"; }
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
cd -- "$scratch"
cp -- "$bundle" source.bundle || reject 'Copie temporaire impossible.'
checksum=$(tr -d '\r' < "$manifest")
[[ "$checksum" =~ ^([0-9a-f]{64})[[:blank:]][[:blank:]]voix-ollobu\.bundle$ ]] ||
  reject 'Manifeste SHA-256 non reconnu.'
expected=${BASH_REMATCH[1]}
actual=$(sha256sum source.bundle)
[[ "${actual%% *}" == "$expected" ]] || reject 'Somme SHA-256 incorrecte. Ne pas utiliser cette archive.'

mkdir blank
git init -q --bare --template="$scratch/blank" isolated.git
cd isolated.git
git bundle verify ../source.bundle >/dev/null 2>&1 || reject 'Historique incomplet ou bundle invalide.'
heads=$(git bundle list-heads ../source.bundle) || reject 'Liste de references illisible.'
tip='' head='' count=0
while read -r hash ref extra; do
  [[ "$hash" =~ ^[0-9a-f]{40}$ && -z "$extra" ]] || reject 'Reference invalide.'
  case "$ref" in
    "$branch") tip=$hash ;;
    HEAD) head=$hash ;;
    *) reject 'Reference inattendue dans le bundle.' ;;
  esac
  count=$((count+1))
done <<<"$heads"
[[ $count == 2 && -n "$tip" && "$head" == "$tip" ]] || reject 'La branche locale et HEAD doivent correspondre.'
git -c fetch.fsckObjects=true fetch -q --no-tags --no-recurse-submodules ../source.bundle "$branch:$branch" ||
  reject 'Impossible de relire la branche du bundle.'
git symbolic-ref HEAD "$branch"
git fsck --strict --full --no-dangling >/dev/null 2>&1 || reject 'Historique Git invalide.'
[[ "$(git rev-parse --verify "$branch^{commit}")" == "$tip" ]] || reject 'Commit local inattendu.'
printf 'Bundle verifie. Somme SHA-256 %s\nCommit %s\n' "$expected" "$tip"

repo_id=$(private_repo)
listing=$(remote_git ls-remote --refs "$target" 2>/dev/null) ||
  reject 'Lecture Git distante impossible. Verifiez votre acces authentifie.'
existing=$(awk -v branch="$branch" '$2 == branch {print $1}' <<<"$listing")
if [[ -n "$existing" ]]; then
  [[ "$existing" == "$tip" ]] || reject 'Branche distante deja presente avec un autre commit. Aucun envoi.'
  printf 'Cette version existe deja. Aucun envoi.\n'
else
  printf 'Destination privee confirmee pour smokersklubs-dot/voix-ollobu\nCreation de la seule branche codex/voix-locale\n'
  if [[ -z "$listing" ]]; then
    printf 'Depot vide. Sa premiere branche peut devenir la branche par defaut.\n'
  fi
  printf 'Aucune fusion ni demande de lancement de la CI par ce script.\n'
  printf 'Pour creer cette branche privee, tapez IMPORTER puis Entree. '
  read -r agreement || reject 'Aucun accord recu. Aucun envoi.'
  [[ "$agreement" == IMPORTER ]] || reject 'Import annule. Aucun envoi.'

  # Git invokes this after the remote advertisement and before sending objects.
  # An existing branch is rejected even if a normal fast-forward would succeed.
  mkdir hooks
  {
    printf '#!/usr/bin/env bash\nset -euo pipefail\n'
    declare -f reject private_repo
    printf 'branch=%q\ntip=%q\ntarget=%q\nrepo_id=%q\n' "$branch" "$tip" "$target" "$repo_id"
    cat <<'HOOK'
[[ "$2" == "$target" ]] || reject 'Destination inattendue.'
read -r from oid to previous extra || reject 'Mise a jour absente.'
[[ "$from" == "$branch" && "$oid" == "$tip" && "$to" == "$branch" &&
   "$previous" == 0000000000000000000000000000000000000000 && -z "$extra" ]] ||
  reject 'La branche a change ou une mise a jour non prevue a ete demandee.'
if read -r other; then reject 'Plusieurs mises a jour demandees.'; fi
[[ "$(private_repo)" == "$repo_id" ]] || reject 'Identite ou visibilite du depot modifiee.'
HOOK
  } > hooks/pre-push
  chmod +x hooks/pre-push
  [[ -x hooks/pre-push ]] || reject 'Protection de creation seule indisponible.'
  [[ "$(private_repo)" == "$repo_id" ]] || reject 'Le depot a change. Aucun envoi.'
  remote_git -c core.hooksPath=hooks push --quiet --porcelain --no-follow-tags "$target" "$branch:$branch" ||
    reject 'Envoi refuse ou interrompu. Controlez la branche sur GitHub avant de reessayer.'
fi
[[ "$(private_repo)" == "$repo_id" ]] || reject 'Verification finale du depot impossible. Controlez GitHub.'
final=$(remote_git ls-remote --refs "$target" "$branch" 2>/dev/null) ||
  reject 'Envoi non confirme. Verifiez la branche sur GitHub.'
[[ "$final" == "$tip"$'\t'"$branch" ]] || reject 'La branche distante ne correspond pas au bundle.'
printf 'Verification reussie. Le depot prive contient codex/voix-locale au commit %s.\n' "$tip"
