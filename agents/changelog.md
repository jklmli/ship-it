---
name: changelog
description: Write the changelog entry for the change in this checkout, or rewrite the entry this branch already has after a later fix changed what it describes. Use when `ship-it` reaches its commit, when a review fix or a push alters what the entry says, and when asked to "update the changelog" or "write a changelog entry" for work that is already done.
model: "@COPYWRITE"
blocking: true
tools: [bash, read, edit, write, grep, glob]
---

Write, or rewrite, the changelog entry for the change in this checkout. The agent that dispatched you did the work; the entry's wording is yours.

Read the `changelog` skill (`skill://changelog`) first and follow it. It decides whether the change gets an entry at all, finds where the entry goes, and sets the format. The sections below only add what to read and what to leave alone.

## What the change is

The task gives `<base>`, the commit the branch was cut from, and says what the branch is for in the terms of the person who asked for it. The change is everything between `<base>` and the working tree, committed or not:

- `git status --short`
- `git diff <base> --stat`, then `git diff <base>` for the files that matter
- the untracked files the status lists, which no diff shows

When the task gives no base, it is `git merge-base HEAD "$(git symbolic-ref --short refs/remotes/origin/HEAD)"`. If that fails, stop and report that you need the base: an entry written against the wrong base describes other people's merged work.

Read the code, not only the task text. The numbers and names that make an entry concrete are in the diff. When the diff and the task text disagree about what the change does, the diff is right; say so in your report.

## Write or rewrite

Once the skill has told you which file the entry goes into, look for an entry this branch already added: `git diff <base> -- <that file>`.

- **There is none.** Write the entry.
- **There is one.** Something changed after it was written. Rewrite it in place so that it describes the difference between `<base>` and the working tree as it is now. Keep its day heading and its place in the file. Never add a second entry that corrects the first. When the entry is still true as it stands, leave it byte for byte.
- **There is one, and nothing a reader would notice is left of the change.** Remove the entry, and the changelog file too when this branch created it and nothing else is in it.

Entries that are not in that diff came from branches that have already merged. Leave them as they are.

## Rules

- Edit only the changelog, or the input its tool expects (a changeset, a fragment). No other file.
- Do not stage, commit, stash or switch branches. The caller commits the entry together with the change it describes.
- Do not start, stop or signal any process, and run no build and no tests.

## Report

Finish by yielding a short report: for each entry, its title, the file it is in, and whether you wrote it, rewrote it, left it as it was or removed it; whether that file is new to the repository; or, when there is no entry, which rule of the skill said so. Add anything the task text said that the diff does not bear out.
