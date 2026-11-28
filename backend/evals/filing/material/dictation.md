## Robin message 4 — 2026-10-15T10:43:38Z

Okay so, thinking out loud about the plan for the directory audit proof of concept. A few rules I want to keep. First, we give timelines in weeks, never in promised percentages, and we do not promise any pass rate for getting through the phone menus. Second, we evaluate on about three hundred real calls, not on mocks. I decided that, it is how we will judge the thing.

Staffing: me at half time, one full-time AI engineer, and maybe a second engineer at a quarter to half time. That is what I am going with.

On the stack: keep LiveKit as it is, and compare the cloud models from AWS against the incumbent for classifying who answered, human or machine. Tentative, we may change it after the first tests.

Question I do not have an answer to: may the agent say that it is a robot, or may it pose as a human? Alex said earlier that a caller who admits being a robot gets hung up on. I need to ask Acme legal what is allowed, and I need to ask Alex what he wants.

Also: version one is not a working solution, it turns unknowns into knowns. That is how I want to present it.

I worry that one to one and a half months is not enough for all this. Just a worry, I have no evidence.

Another question: is the stage after PoC 0.1 an MVP, or another PoC? Annika will ask Alex.

And who builds the offline replay dataset, the recorded calls we replay to test changes? Nobody owns it yet.

Whose account and licence do we use for the sponsor's tooling, ours or Acme's? Open.

During a live call, when a human picks up, the classifier should notice in real time. I think that is the right way but it is a hunch.

Now let me paste the outline from Annika:

"""
Acme PoC1 Proposal, standard Time and Materials proposal with a budget cap.
1. Objectives and purpose: business problem, expected value.
2. Roadmap and PoC1 positioning: overall roadmap, PoC1 as version one, possible move to MVP.
3. PoC1 scope: deliverables, boundaries, success criteria.
4. Architecture and stack.
5. Team, timeline and budget cap.
"""

So that is Annika's proposed outline, with a budget cap.

One more idea, an option: the AI does about ninety percent of the calls and humans finish the rest, the hard ones. Not decided, just an option.
