----------------------------- MODULE Counter -----------------------------
EXTENDS Naturals
CONSTANT Atomic
VARIABLES pc, local, count
vars == <<pc,local,count>>
Threads == 1..2
Init == /\ pc = [i \in Threads |-> 0]
        /\ local = [i \in Threads |-> 0]
        /\ count = 0
Step(i) ==
    /\ pc[i] < 3
    /\ pc' = [pc EXCEPT ![i] = @ + 1]
    /\ local' = CASE pc[i] = 0 -> [local EXCEPT ![i] = count]
                   [] pc[i] = 1 /\ ~Atomic -> [local EXCEPT ![i] = @ + 1]
                   [] OTHER -> local
    /\ count' = CASE pc[i] = 1 /\ Atomic -> count + 1
                   [] pc[i] = 2 /\ ~Atomic -> local[i]
                   [] OTHER -> count
Done == \A i \in Threads : pc[i] = 3
Next == (\E i \in Threads : Step(i)) \/ (Done /\ UNCHANGED vars)
Correct == Done => count = 2
=============================================================================
