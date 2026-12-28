# Classification Metric Evidence Audit

A Claude Code skill plus deterministic Python standard-library helper for reconciling exact one-vs-rest confusion counts and classification metrics with declared synthetic truth/prediction pairs. Supports explicitly requested micro and strict macro averages; no model training, private datasets, weights or automatic source interpretation.

Install as a project skill by cloning this repository into a new directory; the nested `.claude/skills/classification-metric-evidence-audit/SKILL.md` is the Claude Code project skill. For a personal installation, inspect the source first and use a non-existing destination:

```sh
git clone https://github.com/3more102/claude-skill-classification-metric-evidence-audit.git
cd claude-skill-classification-metric-evidence-audit
src=.claude/skills/classification-metric-evidence-audit
dest="$HOME/.claude/skills/classification-metric-evidence-audit"
test ! -e "$dest" && test ! -L "$dest" && mkdir -p "$(dirname "$dest")" && cp -R "$src" "$dest"
```

In Claude Code, invoke `/classification-metric-evidence-audit` and provide a synthetic JSON input. The skill can be invoked explicitly, and does not request broad tool permissions. CLI and native test usage (POSIX Python 3.10+):

```sh
S=.claude/skills/classification-metric-evidence-audit
python3 "$S/scripts/audit.py" "$S/examples/complete.json"
python3 -m unittest discover -s "$S/tests" -v
```

See [input schema](.claude/skills/classification-metric-evidence-audit/schema.md), complete, contradicted, and incomplete examples. Exit 0 PASS, 1 FAIL, 2 REVIEW, 3 INVALID. The file reader is local/read-only and detects observed file changes, rejects final-component symlinks and nonregular files; never use private/medical data. Native offline CLI tests only; no live Claude invocation or commercial/model-performance claim.

Format guidance: [Claude Code skills](https://code.claude.com/docs/en/skills) and [Agent Skills specification](https://agentskills.io/specification).
