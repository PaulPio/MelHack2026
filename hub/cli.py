"""Talk to the agent by typing, with no hardware. Also the backup if the Charm fails on stage.

  python cli.py "Give me my daily brief"
  python cli.py --speak "What time is it?"   # also writes reply.wav
  python cli.py                              # interactive
"""
import argparse

from agent import Agent
from audio import pcm_to_wav


def run(agent: Agent, text: str, speak: bool):
    reply = agent.ask(text)
    print(f"[LCD] {reply.headline}\n{reply.speech}\n")
    if speak:
        from speech import synthesize

        pcm, rate = synthesize(reply.speech)
        with open("reply.wav", "wb") as f:
            f.write(pcm_to_wav(pcm, rate))
        print("Wrote reply.wav")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("text", nargs="*", help="What to say. Omit for interactive mode.")
    p.add_argument("--speak", action="store_true", help="Also synthesize the reply to reply.wav")
    args = p.parse_args()

    agent = Agent()
    if args.text:
        run(agent, " ".join(args.text), args.speak)
        return
    print("Type to talk to Charm. Ctrl-D to quit.")
    while True:
        try:
            text = input("> ").strip()
        except EOFError:
            break
        if text:
            run(agent, text, args.speak)


if __name__ == "__main__":
    main()
