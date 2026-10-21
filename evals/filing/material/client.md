00:03:12

Annika Dombrow: So that is why Robin is here, as our expert on phone menus, the IVRs.
Robin Vale: Yeah, happy to be here.
Annika Dombrow: Kim, a quick intro for you. We are all from Fabrikam. Ilan leads healthcare for us, Yulia is our delivery manager and owns all the engineers working with Acme. We prepared the usual deck, and we also did a small proof of concept on the phone-menu problem, because Jordan told us the trouble he hit with his first version, going around in circles in the menu tree. We had just one week to play with it.

00:05:40

Annika Dombrow: Let us go to the next slide. The idea: the national provider directory lists about twelve million records. Plenty of them are phantom listings, a clinician who left or a number that rings nowhere. Insurers get fined for that. Acme data is fresher, so we want evidence that Acme data beats the directory.

Alex Marlowe: Right. And just so we are clear on scope, what I want now is a PoC, version one, one time and very targeted. I do not want continuous monitoring. A million calls a month is something we design later, only if this works. Do not build for that now.

Robin Vale: A middle way would be to call a sample and extrapolate.

Alex Marlowe: That works for me.

00:11:02

Kim Hartwell: What do we say when the practice picks up? That matters.

Alex Marlowe: My view: if the call says it is on behalf of insurance companies, verifying provider directory data, is the clinician here, accepting new patients, next opening, practices will answer. I expect that to be accepted. If it says an AI assistant is booking an appointment for someone, they will hang up. That is what I would expect.

Annika Dombrow: Jordan told us the same, second hand. He saw that saying it is the Medicare directory gets more openness than saying it is from Acme.

Alex Marlowe: Yes, that is what I heard too.

00:15:30

Robin Vale: On numbers: of the twelve million records I would guess about a million actually need calling, the rest are clearly dead or clearly fine from other data. That is my estimate, not measured.

Alex Marlowe: A million is fine for the study.

00:18:45

Ilan Korver: Roman built a crawler last week. Let me describe what it does: it calls a mock phone menu once, records the tree, then on later calls it presses the right digits straight away. That was a demo on our own mock menu, not on a live clinic.

Kim Hartwell: Nice. Does that work on real systems?

Ilan Korver: Unknown. That is the point of version one.

00:23:10

Alex Marlowe: One thing I cannot answer yet: of the practices we call, what share ends in a verified listing, I mean we got a human, and confirmed the clinician? I need that number before I can take this upstairs.

Robin Vale: We can define it, but we do not know it. It is a question for you, what counts as verified for the insurers.

Alex Marlowe: I will find out.

00:26:00

Annika Dombrow: Next steps: Robin writes the one-pager, Yulia plans the team.
Alex Marlowe: Good. Thanks everybody.
