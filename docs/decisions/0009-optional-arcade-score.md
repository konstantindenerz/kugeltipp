# 9. An arcade score, optional

Learning a new layout is slow and the numbers that matter (time per key,
error rate) move slowly too. Something has to reward the next ten keys.

Decision: points, combos and word verdicts like a rhythm game, drawn next to
the keyboard. The score follows the learning rules instead of competing with
them: the focus key counts double, a mistake costs the combo, and a word only
earns its bonus without a mistake, matching that the cursor stops on errors.
It is a switch in the menu, because some people find it distracting.

Consequences: the score sits compact in the bottom right corner, 12 columns
wide, so the keyboard stays centred; a first version beside the keyboard
pushed it off centre. On a uConsole the corner is free as it is. On wide
screens the keyboard gives up a size for it, never below the middle one, and
on large ones the score grows to double size; otherwise it goes into one line.
The high score is stored with the other progress.
