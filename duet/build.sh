#!/usr/bin/env bash
# Build the IRRM desk for Claude Duet.
#
# Copies the repository files the desk needs into the irrm-desk skill, so the
# repository stays the single source of truth, then writes two zips to
# duet/dist/: the plugin, and the skill on its own.
#
# Run from anywhere: duet/build.sh
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/.." && pwd)"
dist="$here/dist"
stage="$dist/irrm-desk"
skill="$stage/skills/irrm-desk"

# IRRM skills the desk uses. The live-check skills (dashboard, summary) are left out.
skills=(irrm-symbol-scout irrm-strategy irrm-backtest irrm-indicators irrm-paper-trading irrm-market-analysis)

rm -rf "$dist"
mkdir -p "$dist"
cp -R "$here/plugin" "$stage"

repo="$skill/repo"
mkdir -p "$repo/strategy" "$repo/skills"
cp "$root/strategy/ACTIVE.md" "$repo/strategy/"
cp -R "$root/strategy/references" "$repo/strategy/"

for name in "${skills[@]}"; do
  src="$root/.agents/skills/$name"
  if [[ ! -f "$src/SKILL.md" ]]; then
    echo "build.sh: missing $src/SKILL.md" >&2
    exit 1
  fi
  cp -R "$src" "$repo/skills/$name"
  # Only the top-level SKILL.md should be discovered as a skill.
  mv "$repo/skills/$name/SKILL.md" "$repo/skills/$name/INSTRUCTIONS.md"
done

commit="$(git -C "$root" rev-parse --short HEAD 2>/dev/null || echo unknown)"
dirty=""
if [[ -n "$(git -C "$root" status --porcelain -- strategy .agents duet/plugin 2>/dev/null)" ]]; then
  dirty=" (with uncommitted changes)"
fi
cat > "$repo/SNAPSHOT.md" <<EOF
# Repository snapshot

- Commit: $commit$dirty
- Built: $(date -u +%Y-%m-%dT%H:%MZ)
- Skills: ${skills[*]}

Rebuild with \`duet/build.sh\` and reinstall whenever \`strategy/\` or \`.agents/skills/\` changes.
EOF

(cd "$stage" && zip -qr "$dist/irrm-desk-plugin.zip" .)
(cd "$stage/skills" && zip -qr "$dist/irrm-desk-skill.zip" irrm-desk)

echo "Built from $commit$dirty:"
echo "  $dist/irrm-desk-plugin.zip"
echo "  $dist/irrm-desk-skill.zip"
