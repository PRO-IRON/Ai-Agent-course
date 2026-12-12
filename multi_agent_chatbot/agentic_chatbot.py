import asyncio
import os

import chainlit as cl
from agents import InputGuardrailTripwireTriggered, Runner, SQLiteSession
from nutrition_agent import breakfast_advisor_guarded, exa_search_mcp
from openai.types.responses import ResponseTextDeltaEvent

# The course agents share one MCP client. One request owns its connection at a time.
exa_connection_lock = asyncio.Lock()


@cl.on_chat_start
async def on_chat_start():
    session = SQLiteSession(cl.user_session.get("id"))
    cl.user_session.set("agent_session", session)


@cl.on_message
async def on_message(message: cl.Message):
    try:
        async with exa_connection_lock, exa_search_mcp:
            await stream_reply(message)
    except InputGuardrailTripwireTriggered:
        await cl.Message(content="Please ask about food, nutrition, or breakfast planning.").send()


async def stream_reply(message: cl.Message):
    session = cl.user_session.get("agent_session")

    result = Runner.run_streamed(
        breakfast_advisor_guarded,
        message.content,
        session=session,
    )

    msg = cl.Message(content="")
    async for event in result.stream_events():
        # Stream final message text to screen
        if event.type == "raw_response_event" and isinstance(
            event.data, ResponseTextDeltaEvent
        ):
            await msg.stream_token(token=event.data.delta)
            print(event.data.delta, end="", flush=True)

        elif (
            event.type == "raw_response_event"
            and hasattr(event.data, "item")
            and hasattr(event.data.item, "type")
            and event.data.item.type == "function_call"
            and len(event.data.item.arguments) > 0
        ):
            async with cl.Step(name=f"{event.data.item.name}", type="tool") as step:
                step.input = event.data.item.arguments
                print(
                    f"\nTool call: {
                        event.data.item.name} with args: {
                        event.data.item.arguments}"
                )

    await msg.update()


@cl.password_auth_callback
def auth_callback(username: str, password: str):
    if (username, password) == (
        os.getenv("CHAINLIT_USERNAME"),
        os.getenv("CHAINLIT_PASSWORD"),
    ):
        return cl.User(
            identifier="Student",
            metadata={"role": "student", "provider": "credentials"},
        )
    else:
        return None
