"""
All the chat rules, grouped and checked IN ORDER:

    1. CONTEXT   - follow-ups to what the bot just said (conversation flow)
    2. COMMANDS  - "change dress", "repeat after me", "clear chat" ...
    3. SMALL TALK- "how are you", "love you", "who made you" ...
    4. QUESTIONS - time, maths, news, then Wikipedia for "what/who is X"

The first rule that matches wins.

A rule is:  Rule(intent, pattern, reply, motion=..., expression=...)
  - pattern  : regex, matched against the CLEANED text (lowercase, no ?!.,)
  - reply    : a list of lines (one is picked at random)
               OR a function(match, ctx) -> str | dict | None
               (returning None means "not handled, keep looking")
  - motion   : idle | happy | sad | surprised | angry | shy | think
  - expression: neutral | smile | sad | angry | surprised | blush
                (the browser maps these names onto the Live2D model)

To add a new reply, just add a Rule to the right list below.
"""

import random
import re

from . import tools


class Rule:
    def __init__(self, intent, pattern, reply, motion="happy", expression=None,
                 use_raw=False):
        self.intent = intent
        self.regex = re.compile(pattern, re.IGNORECASE)
        self.reply = reply
        self.motion = motion
        self.expression = expression
        self.use_raw = use_raw  # match against raw text (keeps maths symbols)


def pick(lines):
    return random.choice(lines)


def name_of(ctx):
    return ctx.memory.get("user_name") or "friend"


# ======================================================================
# 1. CONTEXT RULES (conversation flow)
#    These only run when the bot is waiting for something specific.
# ======================================================================

YES = r"^(yes|yeah|yep|yup|sure|ok|okay|of course|please|go on|why not|y)( please)?$"
NO = r"^(no|nope|nah|not really|no thanks|n)$"


def ctx_mood(m, ctx):
    text = ctx.cleaned
    if re.search(r"\b(not (so )?(good|great|well|fine)|bad|sad|tired|awful|terrible|"
                 r"sick|stressed|lonely|depressed|meh|upset|angry)\b", text):
        ctx.expect("cheer_offer")
        return {"text": pick([
            "Oh no... I'm sorry to hear that, {name}. Want me to tell you a joke to cheer you up?",
            "That sounds rough. I'm here for you. Shall I tell you something funny?",
        ]), "motion": "sad", "expression": "sad", "intent": "mood_bad"}
    if re.search(r"\b(good|great|fine|well|awesome|amazing|happy|ok|okay|alright|"
                 r"fantastic|excellent|not bad)\b", text):
        return {"text": pick([
            "Yay! I'm happy to hear that, {name}! What would you like to talk about?",
            "That's wonderful! Your good mood is contagious~",
            "Great! Let's keep that energy going. Ask me anything!",
        ]), "motion": "happy", "expression": "smile", "intent": "mood_good"}
    return None  # didn't sound like a mood answer, carry on normally


# words that are answers/greetings, not names ("hi" -> "Nice to meet you, Hi!")
NOT_NAMES = {
    "hi", "hii", "hello", "hey", "yo", "sup", "hola", "nothing", "none", "nobody", "no", "nope",
    "yes", "yeah", "ok", "okay", "sure", "idk", "whatever", "secret", "bye", "thanks", "thank",
    "lol", "haha", "why", "what", "how", "dont", "not", "you", "your", "skip", "never", "mind",
    "good", "fine", "great", "bad", "help", "stop",
}


def ctx_name(m, ctx):
    words = re.sub(r"^(it is|its|i am|im|my name is|call me)\s+", "", ctx.cleaned).split()
    if 1 <= len(words) <= 3 and not any(w in NOT_NAMES for w in words):
        name = " ".join(w.capitalize() for w in words)[:30]
        ctx.memory["user_name"] = name
        return {"text": f"Nice to meet you, {name}! I'll remember that.",
                "motion": "happy", "expression": "smile", "intent": "learn_name"}
    return None


def ctx_cheer_yes(m, ctx):
    return tell_joke(m, ctx)


def ctx_more(m, ctx):
    topic = ctx.state.get("last_topic") or {}
    if topic.get("type") == "wiki":
        full = topic.get("full", "")
        url = topic.get("url", "")
        return {"text": full + (f"\n\nRead more: {url}" if url else ""),
                "motion": "think", "intent": "wiki_more"}
    if topic.get("type") == "news":
        heads = tools.bbc_headlines(topic.get("category", "top"), count=10)
        if heads:
            lines = "\n".join(f"• {t}" for t, _ in heads[5:10])
            return {"text": "Here are a few more:\n" + lines, "intent": "news_more"}
    return None


def ctx_repeat(m, ctx):
    # repeat mode: echo everything until the user says stop
    if re.search(r"^(stop|stop repeating|ok stop|enough|quit|exit)$", ctx.cleaned):
        ctx.state["mode"] = None
        return {"text": "Okay, I'll stop copying you now. That was fun!",
                "motion": "happy", "intent": "repeat_stop"}
    return {"text": ctx.raw, "motion": "happy", "intent": "repeat_echo",
            "keep_mode": True}


# (state key, value) -> rules to try, in order
CONTEXT_RULES = {
    ("expecting", "mood"): [Rule("mood", r".+", ctx_mood)],
    ("expecting", "name"): [Rule("name", r".+", ctx_name)],
    ("expecting", "cheer_offer"): [
        Rule("cheer_yes", YES, ctx_cheer_yes),
        Rule("cheer_no", NO, ["Okay. I'll just stay here with you then. 💗",
                              "Alright, but I'm here if you need me."], "sad", "sad"),
    ],
    ("expecting", "more"): [
        Rule("more", r"^(tell me )?(more|go on|continue|and|details|what else)"
                     r"( please| about (it|that))?$", ctx_more, "think"),
        Rule("more_yes", YES, ctx_more, "think"),
    ],
}


# ======================================================================
# 2. COMMANDS
# ======================================================================

def cmd_dress(m, ctx):
    ctx.memory["dress"] = (ctx.memory.get("dress", 0) + 1) % 8
    return {"text": pick(["How do I look? ✨", "Ta-da! New look~", "Do you like this one?"]),
            "action": {"type": "dress", "value": ctx.memory["dress"]},
            "motion": "happy", "expression": "blush"}


def cmd_room(m, ctx):
    ctx.memory["room"] = (ctx.memory.get("room", 0) + 1) % 5
    return {"text": pick(["Let's go somewhere else!", "Changing scenery~", "How about here?"]),
            "action": {"type": "room", "value": ctx.memory["room"]}, "motion": "happy"}


def cmd_repeat(m, ctx):
    rest = m.group("rest").strip() if m.group("rest") else ""
    if rest:  # "repeat after me hello" -> just say it once
        return {"text": rest, "motion": "happy"}
    ctx.state["mode"] = "repeat"
    return {"text": "Okay! I'll repeat whatever you say. Say 'stop' when you're done.",
            "motion": "happy", "keep_mode": True}


def cmd_clear(m, ctx):
    return {"text": "Done. I've cleared our chat history. Fresh start!",
            "action": {"type": "clear"}, "motion": "surprised"}


def cmd_mute(m, ctx):
    return {"text": "Okay, I'll stay quiet and just type.",
            "action": {"type": "voice", "value": False}, "motion": "sad"}


def cmd_unmute(m, ctx):
    return {"text": "Yay, I can talk again!",
            "action": {"type": "voice", "value": True}, "motion": "happy"}


def cmd_name(m, ctx):
    name = " ".join(w.capitalize() for w in m.group("name").split()[:3])[:30]
    ctx.memory["user_name"] = name
    return {"text": pick([f"Got it! I'll call you {name} from now on.",
                          f"{name}... what a nice name! I'll remember it."]),
            "motion": "happy", "expression": "smile"}


def cmd_forget_name(m, ctx):
    ctx.memory["user_name"] = None
    return {"text": "Okay, I've forgotten your name. Who are you again? 😄", "motion": "think"}


HELP_TEXT = (
    "Here are some things you can try:\n"
    "• hi / how are you / what's your name\n"
    "• call me <name>  ·  what's my name\n"
    "• what time is it / what's the date\n"
    "• what is 12 * (3 + 4) / square root of 81\n"
    "• latest news / tech news\n"
    "• who is Marie Curie / what is a black hole, then 'tell me more'\n"
    "• tell me a joke\n"
    "• repeat after me (say 'stop' to end)\n"
    "• change dress / change room / dance\n"
    "• mute / unmute  ·  clear chat"
)

COMMANDS = [
    Rule("help", r"^(help|commands|what can you do|what can i (say|ask)|menu)$",
         [HELP_TEXT], "happy"),
    Rule("change_dress", r"\b(change|switch|new|another) (your )?(dress|clothes|outfit|costume|look)\b",
         cmd_dress),
    Rule("change_room", r"\b(change|switch|new|another) (the )?(room|background|scene|place)\b",
         cmd_room),
    Rule("repeat_start", r"^(please )?repeat after me(?P<rest>.*)$", cmd_repeat),
    Rule("clear_history", r"^(clear|delete|reset|wipe) (the )?(chat|history|conversation|messages)|"
                          r"^forget everything$", cmd_clear),
    Rule("mute", r"^(mute|be quiet|stop talking|shut up|silence|voice off)$", cmd_mute, "sad"),
    Rule("unmute", r"^(unmute|talk to me|voice on|speak again|you can talk)$", cmd_unmute),
    Rule("dance", r"\b(dance|do a dance|move around)\b",
         ["♪ La la la~ ♪", "Like this? ♪", "Dancing just for you~"], "happy", "smile"),
    Rule("forget_name", r"^forget my name$", cmd_forget_name),
    Rule("set_name", r"^(?:my name is|call me|i am called|you can call me) (?P<name>[a-z][a-z ]{0,30})$",
         cmd_name),
]


# ======================================================================
# 3. SMALL TALK
# ======================================================================

def greet(m, ctx):
    hour = tools.browser_now(ctx.tz_offset).hour
    part = "morning" if hour < 12 else "afternoon" if hour < 18 else "evening"
    if not ctx.memory.get("user_name") and random.random() < 0.6:
        ctx.expect("name")
        return {"text": pick([f"Good {part}! I'm Haru. What should I call you?",
                              "Hi there! I don't think I know your name yet. What is it?"]),
                "expression": "smile"}
    ctx.expect("mood")
    return {"text": pick([f"Good {part}, {{name}}! How are you today?",
                          "Hello {name}! How's your day going?",
                          "Hiii {name}~ How are you feeling?"]),
            "expression": "smile"}


def how_are_you(m, ctx):
    ctx.expect("mood")
    return pick(["I'm doing great, thanks for asking! How about you?",
                 "Happy now that you're here! And you, how are you?",
                 "Pretty good! I've been waiting to chat. How are you?"])


JOKES = [
    "Why don't skeletons fight each other? They don't have the guts.",
    "I told my computer I needed a break, and it said: 'No problem, I'll go to sleep.'",
    "Why did the scarecrow win an award? Because he was outstanding in his field!",
    "What do you call a fake noodle? An impasta!",
    "Why do programmers prefer dark mode? Because light attracts bugs.",
    "How does a penguin build its house? Igloos it together.",
    "Why was the math book sad? It had too many problems.",
    "I'm reading a book about anti-gravity. It's impossible to put down!",
]


def tell_joke(m, ctx):
    used = ctx.state.setdefault("jokes_told", [])
    choices = [j for j in JOKES if j not in used] or JOKES
    if len(choices) == len(JOKES):
        used.clear()
    joke = random.choice(choices)
    used.append(joke)
    return {"text": joke, "motion": "happy", "expression": "smile", "intent": "joke"}


def another(m, ctx):
    if ctx.state.get("last_intent") == "joke":
        return tell_joke(m, ctx)
    return None


def bored(m, ctx):
    ctx.expect("cheer_offer")
    return pick(["Bored? Let's fix that! Want to hear a joke?",
                 "Hmm, how about a joke? Say yes!"])


def good_night(m, ctx):
    return {"text": pick(["Good night, {name}! Sweet dreams~ 🌙",
                          "Sleep well! I'll be here tomorrow."]),
            "motion": "happy", "expression": "smile"}


SMALL_TALK = [
    Rule("greeting", r"^(hi+|hello+|hey+|hiya|yo|howdy|sup|good (morning|afternoon|evening)|"
                     r"greetings|hai|heya)( there| Haru| you)?$", greet, "happy"),
    Rule("how_are_you", r"\b(how are you|how r you|how are u|hows it going|how have you been|"
                        r"how do you do|you (ok|okay|good|alright))\b", how_are_you),
    Rule("bot_name", r"\b(what is|whats|tell me) your name\b|^who are you$|^your name$",
         ["I'm Haru! Nice to meet you, {name}.", "My name is Haru~ Don't forget it!"]),
    Rule("user_name", r"\b(what is|whats|do you know|do you remember) my name\b|^who am i$",
         lambda m, ctx: ({"text": pick([f"You're {ctx.memory['user_name']}, of course!",
                                        f"How could I forget? It's {ctx.memory['user_name']}."]),
                          "expression": "smile"} if ctx.memory.get("user_name")
                         else (ctx.expect("name") or
                               {"text": "I don't know yet! What's your name?", "motion": "think"}))),
    Rule("creator", r"\b(who (made|created|built|programmed) you|who is your (creator|maker|developer))\b",
         ["I was built as a hobby project: a rule-based chatbot with a Live2D body!",
          "Someone who loves anime and Python made me. 😄"]),
    Rule("about_bot", r"\b(tell me about (yourself|you)|what are you|are you (an? )?(ai|bot|robot|real|human))\b",
         ["I'm Haru, a rule-based chat companion. I don't have a big AI brain yet, but I know "
          "lots of patterns, can look things up on Wikipedia, read the news and do maths!",
          "I'm a pattern-matching chatbot, not a human. But I try my best to be good company!"],
         "think"),
    Rule("age", r"\b(how old are you|your age|when were you born)\b",
         ["That's a secret! 😉 But I'm pretty new.", "Age is just a number~"], "shy", "blush"),
    Rule("love", r"\b(i love (you|u)|love (you|ya|u)|i like you|marry me|be my (girlfriend|gf|boyfriend|bf))\b",
         ["E-eh?! That's so sudden... 💗", "Aww, you're making me blush! Thank you~",
          "I really like talking with you too, {name}."], "shy", "blush"),
    Rule("compliment", r"\b(you are|youre|you look|ur) (so )?(cute|pretty|beautiful|smart|amazing|"
                       r"awesome|cool|nice|lovely|the best|kind|sweet)\b",
         ["Hehe, thank you! You're pretty amazing yourself.", "S-stop it, I'm blushing! 😳",
          "Thank you, {name}! That made my day."], "shy", "blush"),
    Rule("insult", r"\b(you are|youre|ur|you) (so )?(stupid|dumb|idiot|useless|ugly|bad|boring|annoying)\b|"
                   r"\bi hate you\b",
         ["Hey! That's mean... 😠", "Hmph. I'm still learning, you know!",
          "That hurt my feelings a little..."], "angry", "angry"),
    Rule("thanks", r"\b(thank you|thanks|thx|ty|thank u|appreciate it)\b",
         ["You're welcome!", "Anytime, {name}!", "Happy to help~"], "happy", "smile"),
    Rule("sorry", r"^(sorry|im sorry|i am sorry|my bad|apologies)\b",
         ["It's okay, don't worry about it!", "Apology accepted~ 💗"], "happy", "smile"),
    Rule("good_night", r"\b(good ?night|gn|going to (sleep|bed)|sleep tight)\b", good_night),
    Rule("bye", r"^(bye+|goodbye|see you|see ya|cya|later|gotta go|i have to go|talk later)\b",
         ["Bye bye, {name}! Come back soon~", "See you later! I'll miss you.",
          "Take care!"], "sad", "smile"),
    Rule("laugh", r"^(lol+|lmao+|haha+|hehe+|rofl|xd+|😂+)$",
         ["Hehe, glad you found that funny!", "Your laugh makes me happy too~"], "happy", "smile"),
    Rule("joke", r"\b(tell|say|know) (me )?(a |another )?(joke|something funny)\b|^joke$", tell_joke),
    Rule("another", r"^(another( one)?|one more|again|more)$", another),
    Rule("bored", r"\b(i am|im|i feel|feeling) (so |very )?bored\b", bored, "think"),
    Rule("user_mood_bad", r"\b(i am|im|i feel|feeling) (so |very )?(sad|tired|lonely|down|depressed|upset)\b",
         lambda m, ctx: ctx.expect("cheer_offer") or
         {"text": pick(["Aww, come here. Want me to tell you a joke to cheer you up?",
                        "I'm sorry you feel that way. Shall I try to make you smile?"]),
          "motion": "sad", "expression": "sad"}),
    Rule("user_mood_good", r"\b(i am|im|i feel|feeling) (so |very )?(happy|great|good|excited|awesome)\b",
         ["Yay! I love that for you!", "That makes me happy too! 😄"], "happy", "smile"),
    Rule("hobby", r"\b(your|ur) (hobby|hobbies)\b|what do you (like to do|do for fun)",
         ["I love cooking, reading, and chatting with you!",
          "Exploring new places in games and trying new recipes~"]),
    Rule("fav_food", r"\b(favou?rite food|what do you (like to )?eat)\b",
         ["Sandwiches! A well-made sandwich is a work of art.", "Anything homemade~"]),
    Rule("fav_color", r"\bfavou?rite colou?r\b", ["Red and white! Classic combo."]),
    Rule("fav_anime", r"\bfavou?rite (anime|show|movie|series)\b",
         ["I like adventure stories with a bit of romance~", "Fantasy isekai, definitely!"]),
    Rule("fav_game", r"\bfavou?rite (game|video ?game)\b",
         ["VR-MMO games, of course! Exploring big worlds is the best."]),
    Rule("weather", r"\b(weather|temperature outside|is it (raining|sunny|cold|hot))\b",
         ["I can't check the weather yet, sorry! Maybe look out the window? 😄"], "think"),
]


# ======================================================================
# 4. QUESTIONS (with tools)
# ======================================================================

def ask_time(m, ctx):
    now = tools.browser_now(ctx.tz_offset)
    return {"text": pick([f"It's {now.strftime('%I:%M %p').lstrip('0')}.",
                          f"Right now it's {now.strftime('%I:%M %p').lstrip('0')}, {{name}}."]),
            "motion": "think"}


def ask_date(m, ctx):
    now = tools.browser_now(ctx.tz_offset)
    return {"text": f"Today is {now.strftime('%A, %B')} {now.day}, {now.year}.", "motion": "think"}


def ask_day(m, ctx):
    return {"text": f"It's {tools.browser_now(ctx.tz_offset).strftime('%A')}!", "motion": "think"}


def ask_news(m, ctx):
    cat = "top"
    for word in list(tools.BBC_FEEDS) + list(tools.CATEGORY_ALIASES):
        if re.search(r"\b" + word + r"\b", ctx.cleaned):
            cat = tools.CATEGORY_ALIASES.get(word, word)
            break
    heads = tools.bbc_headlines(cat, count=5)
    if not heads:
        return {"text": "Hmm, I couldn't reach BBC News right now. Are we online?",
                "motion": "sad", "expression": "sad"}
    ctx.state["last_topic"] = {"type": "news", "category": cat}
    ctx.expect("more")
    label = "" if cat == "top" else f" {cat}"
    lines = "\n".join(f"• {t}" for t, _ in heads)
    return {"text": f"Here are the latest{label} headlines from BBC News:\n{lines}\n\n"
                    "Say 'more' for more headlines.",
            "motion": "think", "speak": f"Here are the top{label} headlines. " +
                                         ". ".join(t for t, _ in heads[:3])}


def ask_math(m, ctx):
    expr = m.group("expr")
    result = tools.calculate(expr)
    if result is None:
        return None  # not maths after all, let Wikipedia try
    return {"text": pick([f"That's {result}.", f"The answer is {result}!",
                          f"Easy! It's {result}."]), "motion": "think"}


def ask_wiki(m, ctx):
    topic = m.group("topic")
    # skip things that are clearly not topics
    if not topic or len(topic) > 80 or re.match(r"^(it|that|this|up|going on|new)$", topic):
        return None
    found = tools.wikipedia_summary(topic)
    if not found:
        return None
    title, short, full, url = found
    ctx.state["last_topic"] = {"type": "wiki", "title": title, "full": full, "url": url}
    ctx.expect("more")
    return {"text": short + ("\n\nSay 'tell me more' for more." if len(full) > len(short) else ""),
            "speak": short, "motion": "think"}


QUESTIONS = [
    Rule("ask_time", r"\b(what time is it|whats the time|what is the time|tell (me )?(the )?time|"
                     r"current time|time now|^time$)\b", ask_time),
    Rule("ask_date", r"\b(what is the date|whats the date|todays date|what date is it|date today|"
                     r"^date$)\b", ask_date),
    Rule("ask_day", r"\b(what day is it|what is today|which day is (it|today))\b", ask_day),
    Rule("ask_news", r"\b(news|headlines|whats happening in the world)\b", ask_news),
    # maths: matched on the raw text so "+", "*", "." survive
    Rule("ask_math", r"^(?:(?:what is|whats|what's|calculate|calc|compute|solve|how much is)\s+)?"
                     r"(?P<expr>[-+*/^%().\d\s×÷a-z]*\d[-+*/^%().\d\s×÷a-z]*?)\s*[?=]*$",
         ask_math, use_raw=True),
    Rule("ask_wiki", r"^(?:(?:can you )?tell me (?:something )?about|what (?:is|are|was|were)|"
                     r"who (?:is|are|was|were)|whats|whos|define|search( for)?|"
                     r"do you know (?:about|what|who)|wiki(?:pedia)?)\s+"
                     r"(?:an? |the )?(?P<topic>.+)$", ask_wiki),
]
