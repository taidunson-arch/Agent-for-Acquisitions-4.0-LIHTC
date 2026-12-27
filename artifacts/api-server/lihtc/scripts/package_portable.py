#!/usr/bin/env python3
"""
package_portable.py — build the portable (non-Claude) distribution of this skill as a standard .zip
with SKILL.md at the ARCHIVE ROOT and a short description tuned to Perplexity Computer's guidance.

    python package_portable.py [--out-dir DIR] [--skill-dir DIR] [--keep-description]

Why this exists: the two skill runtimes want different packaging, and an external review found the
same two upload blockers recurring across this developer's skills — SKILL.md nested one directory
deep, and a .skill extension — plus a description ~3x Perplexity's ~50-word guidance. Rather than
fixing each export by hand ("twice, downstream"), this script is the once-upstream fix:

  Claude / claude.ai          → the .skill produced by skill-creator's package_skill (files nested
                                under the skill-name folder; long, trigger-phrase-rich description —
                                that format is what Claude's skill loader expects and what the
                                bundled trigger_eval.json was tuned against). Unchanged by this script.
  Perplexity Computer & other → the .zip this script produces: every file at the archive root,
                                .zip extension, and SKILL.md's frontmatter description swapped for
                                PORTABLE_DESCRIPTION below (~50 words, "Load when..." lead).
                                Everything else — scripts, references, assets — is byte-identical.

Both artifacts come from the same source tree, so they cannot drift apart in content; only the
packaging shell and the description differ, and this script is the single place that difference
lives. --keep-description skips the swap if a target runtime prefers the long form.

Standalone-mode note (applies to both artifacts): the ~18 sibling skills named in SKILL.md's
skill-chain section are OPTIONAL routing targets, not dependencies. Nothing in scripts/ imports or
invokes them; a standalone install loses only the cross-skill hand-offs (the E-group reconciliation
tests read N/A, and scope-gate redirects become "tell the user what they need" rather than an
invocable skill).
"""
import argparse
import os
import re
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_SKILL_DIR = os.path.dirname(HERE)

PORTABLE_DESCRIPTION = (
    "Load when the user wants a LIHTC deal modeled in Excel. Builds and independently verifies "
    "9% and 4% tax-credit workbooks from a JSON deal spec — the §42 basis-to-equity chain, bond "
    "test, debt sizing, 15-year pro forma, 66-test compliance battery — and checks existing LIHTC "
    "pro forma workbooks or batch pipelines."
)

EXCLUDE_DIRS = {"__pycache__", "node_modules", ".git"}
EXCLUDE_FILES = {".DS_Store"}


def swap_description(skill_md_text, new_description):
    """Replace the frontmatter description (block-scalar or single-line) with a one-line value."""
    m = re.search(r"^---\s*\n(.*?)\n---\s*\n", skill_md_text, flags=re.S)
    if not m:
        raise ValueError("SKILL.md has no frontmatter block")
    fm = m.group(1)
    fm2 = re.sub(r"^description:\s*>\s*\n(?:[ \t]+\S.*\n?)+", f"description: {new_description}\n",
                 fm + "\n", flags=re.M)
    if fm2 == fm + "\n":
        fm2 = re.sub(r"^description:.*$", f"description: {new_description}", fm + "\n", flags=re.M)
    return skill_md_text[:m.start(1)] + fm2.rstrip("\n") + skill_md_text[m.end(1):]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skill-dir", default=DEFAULT_SKILL_DIR)
    ap.add_argument("--out-dir", default=DEFAULT_SKILL_DIR)
    ap.add_argument("--keep-description", action="store_true",
                    help="keep the long Claude description instead of the ~50-word portable one")
    a = ap.parse_args()

    skill_dir = os.path.abspath(a.skill_dir)
    name = os.path.basename(skill_dir)
    out_zip = os.path.join(os.path.abspath(a.out_dir), f"{name}.zip")

    words = len(PORTABLE_DESCRIPTION.split())
    added = 0
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as z:
        for root, dirs, files in os.walk(skill_dir):
            dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
            for fn in sorted(files):
                if fn in EXCLUDE_FILES or fn.endswith((".pyc", ".zip", ".skill")):
                    continue
                full = os.path.join(root, fn)
                arc = os.path.relpath(full, skill_dir)  # ROOT-relative: SKILL.md lands at archive root
                if arc == "SKILL.md" and not a.keep_description:
                    text = open(full, encoding="utf-8").read()
                    z.writestr(arc, swap_description(text, PORTABLE_DESCRIPTION))
                else:
                    z.write(full, arc)
                added += 1
    print(f"wrote {out_zip} — {added} files, SKILL.md at archive root, "
          f"description {'unchanged' if a.keep_description else f'swapped to {words}-word portable form'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
