# Illustrative investigation reports

All numbers and paths here are synthetic and do not describe the current computer.

## Low storage, limited history

A test user chose a trigger of 12% and a target of 20% on a 100 GB volume. Free space was exactly 12 GB. The state moved from HEALTHY through LOW_STORAGE to INVESTIGATING. Two samples were available. No time-to-trigger forecast was issued.

The pass observed 6 GB of direct files in a Videos folder and 1 GB in inferred browser cache storage. One folder was inaccessible. The queue contained 36 remaining directories. The report was marked partial. Two video names shared an extension and length. That observation did not establish identical contents.

The operator reviewed a 3 GB recording. A copy would free zero source bytes. A move could release up to its logical length. The operator skipped it. No source change occurred. With cleanup disabled and the drive below its target, the monitor remained latched low.

## Verified move with insufficient recovery

An operator explicitly approved moving a synthetic 3 GB recording to another identified NTFS volume. The empty target name, headroom, identity and policy were checked. The temporary copy matched by size and SHA-256. The executor committed the target and removed the approved source. The measured free-space delta was +2.9 GB because other activity consumed 0.1 GB. Verified logical removal was 3 GB. The monitor remained low because the configured target was still unmet. No further file operation was authorized.

## Changed source

An installer archive grew after proposal creation. The identity check observed a different length and expired the proposal. No transfer ran. A new scan and new review are needed.
