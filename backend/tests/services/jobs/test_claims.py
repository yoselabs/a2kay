from __future__ import annotations

import asyncio

from a2kay.services.jobs.claims import ClaimStore, InMemoryClaims


def test_tokens_fence_release_and_takeover_and_allow_the_holder_to_retry() -> None:
    async def go() -> None:
        store = ClaimStore()
        first, second = InMemoryClaims(store), InMemoryClaims(store)
        original = await first.take("read-the-call", "harbor")
        assert await second.take("read-the-call", "island") == original
        renewed = await first.take("read-the-call", "harbor")
        assert renewed.token != original.token
        assert not await second.take_over(original, "island")
        assert not await first.release(original)
        replacement = await second.take_over(renewed, "island")
        assert replacement is not None
        assert replacement.token != renewed.token
        assert not await first.release(renewed)
        assert await second.list() == [replacement]
        assert await second.release(replacement)
        assert await first.list() == []

    asyncio.run(go())
