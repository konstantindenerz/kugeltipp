# 4. Unlock keys one at a time, by confidence

Fixed lessons (home row first, then top row) do not fit a keyboard where the
letters are somewhere else, and they bore you on keys you already know.

Decision: order the letters by frequency in the language, start with six, and
unlock the next one when all unlocked keys are learned and still good.
Learned means: at least 15 hits and a confidence of 1 at the end of two
lessons. Still good means a confidence of at least 0.85 right now. Confidence
is speed against the target times an accuracy factor, both from moving
averages; the error average of a new key starts at 15%.

An earlier version counted a key as learned once it had reached a confidence
of 1 a single time. One fast stretch in one lesson was enough, and a key that
got slow again never held anything up. In a simulation about a third of all
unlocks happened while some unlocked key was below 0.85.

Consequences: the order depends on the language, so progress is kept per
language and mode. Capitals count as one unit, the shift key.
