---
name: changelog
description: Record what a change does in the repository's changelog, starting docs/changelog/index.md when the repository has none. Use before the first commit of a change that will become a pull request, as part of ship-it, and when asked to "update the changelog" or "write a changelog entry".
---

# Changelog

Every change that someone would notice gets an entry in the repository's changelog, written in the same branch as the change. The entry says what is different now, for a reader who was not there: a teammate next week, or an agent next month deciding whether a behaviour is intended.

Work through the sections in order. Section 1 can end the skill before any file is touched.

## 1. Decide whether this change gets an entry

Write one when the branch changes something a user, an operator or another developer would notice: behaviour, interface, an API or command, performance someone can feel, a configuration or deploy step, the shape of stored data.

Write none for:

- a refactor, a rename or a test that changes nothing observable;
- the changelog itself, and the process of the work: review sweeps, history rewrites, fixes to problems that never left the branch.

An entry that only describes the changelog or the review is noise. When the branch has nothing else to say, stop here: no entry, and no new file.

## 2. Find where the entry goes

Take the first of these that applies:

1. **Someone has said.** The user in this conversation, or `AGENTS.md`, `AGENTS.md.local`, `CLAUDE.md` or `CONTRIBUTING.md`, names the changelog and its rules, or says not to keep one. Do what it says.
2. **A tool writes the changelog file.** Never edit a generated file. Signs of one:
   - a `.changeset/` directory, a `cliff.toml`, a towncrier fragment directory;
   - release-please, semantic-release with its changelog plugin, or standard-version, named in a config file, in `package.json` or in `.github/workflows/`;
   - `git log -3 --format='%an: %s' -- CHANGELOG.md` showing a bot or `chore: release` commits.

   When the tool takes a hand-written input (a changeset, a fragment), add that. Otherwise write nothing: the tool builds the changelog from the commit messages. A tool that only publishes releases and writes no file in the repository (release-drafter, GitHub's generated release notes) is not this rule: carry on down the list.
3. **A hand-written one exists.** A document or folder named changelog, changes, history, news, releases or release notes, in any case and with any extension, at the root, under `docs/`, or in the package the change lives in: `docs/changelog/index.md`, `CHANGELOG.md`, `crates/parser/CHANGELOG.md`, `NEWS.rst`. Use it. With more than one, take the nearest to the files that changed; of two at the same level, the one edited most recently. A change that spans packages with a changelog each gets an entry in each, saying that package's part. Read from the top of the file to the end of the first section that holds an entry, and match what is there: heading style, order, tense, how much detail. In a file that is one run of entries with no sections, read to the end of its first entry. Stop there, whatever the file's size: a changelog can run to thousands of lines, and nothing older changes where the entry goes or how it is written. Its format wins over everything in section 3 except the rules marked **always**. When its entries carry a pull request number, leave the number out until the pull request exists, then add it in a follow-up commit.
4. **There is none, and the repository is the user's to shape.** The entry starts one: create `docs/changelog/index.md` beginning with the line `# Changelog`, and use the format in section 3. Say in your report that the repository now has a changelog.
5. **There is none, and the pull request goes to someone else's project** (an upstream of a fork, or a repository the user cannot push to). Write nothing. A changelog is theirs to start.

## 3. Write the entry

In `docs/changelog/index.md`, newest day first:

```markdown
# Changelog

## 2026-03-14

**Exports: a CSV keeps its filters** -- an export ignored the filters on the page and always
returned every row, so a filtered view of 40 orders downloaded all 3,000. The export now
sends the same filters as the table, and the file name carries the date range.

**Files:**
- `src/exports/buildExportQuery.ts` -- takes the table's filter state
- `src/pages/OrdersPage.tsx` -- passes the filters to the export button
```

- **The day** is today's date from `date +%F`, as a `## YYYY-MM-DD` heading. Reuse today's heading when it is already there; otherwise add it above the newest one. It is the day the entry was written, and it stays that day.
- **The title**, in bold, is the area and what is now true: "Exports: a CSV keeps its filters", not "Fix export bug". Then ` -- ` and the body.
- **The body** is plain prose: what was wrong or missing, in the terms of the person who met it, then what happens now. Give the numbers and names that make it concrete. Include what an operator must do, if anything.
- **`**Files:**`** is optional. Add it when the change spans several files and a reader would want the way in: one line per file or group, each with what changed there.
- **Always: one entry per coherent change.** A branch that does two unrelated things gets two entries. Never one combined entry for everything on the branch.
- **Always: describe the net result**, the difference between the base and the tip. Not the order the work happened in, not the approaches that were dropped, not the commits.
- **No** pull request numbers, branch names, commit hashes or author names. Git already has them, and they are not known yet when the entry is written.

## 4. Keep it true

The entry is part of the change. When a later commit on the same branch alters what the entry describes (a review fix, a renamed option, a dropped feature), edit the entry in place. Never add a second entry that corrects the first: on the day the branch merges, the changelog must describe what merged.

Entries from branches that have already merged are history. Leave them as they are, even when today's change undoes them; today's entry says so.

Two branches often add an entry at the same place, so a rebase or merge can conflict in the changelog. Keep every entry from both sides, with one heading per day and the days still newest first.
