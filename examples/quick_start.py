"""Atlas OS — Quick Start Example

Demonstrates the minimal setup to ask Atlas a question.
"""

import asyncio
from atlasos.os import AtlasOS


async def main():
    atlas = AtlasOS.from_config("config/atlas.yaml")
    await atlas.startup()

    # Ask through the coordinator (routes to the right agent)
    response = await atlas.ask("What should I focus on today?")
    print(response)

    # Ask a specific skill directly
    response = await atlas.ask(
        "How was my sleep this week?",
        skill="health-tracker"
    )
    print(response)

    await atlas.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
