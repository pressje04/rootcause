### What Our Syetem Can Do Without AI

Git bisect narrows down the commit. Delta debugging can help narrow down the changes. Neither necessarily explains the underlying defect.

## Questions to consider:
- Where do these algorithms stop being effective?
- What happens when multiple changes collectively cause a failure?
- Could AI reduce the number of experiments required?
- Is identifying the offending change sufficient to establish a root cause?

### Git Bisect

Uses binary search to figure out which command in the tree caused the error. Essentially like "first bad version".

