"""Strict phrase parsing shared by voice, typed commands and tests."""
from dataclasses import dataclass
import re

@dataclass(frozen=True)
class Command:
    kind: str
    value: float = 0
    duration: float | None = None

ONES = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split()
TENS = ['', '', 'twenty', 'thirty', 'forty', 'fifty', 'sixty', 'seventy', 'eighty', 'ninety']
NUMBERS = {}
for number in range(1, 181):
    rest = number % 100
    tail = ONES[rest] if rest < 20 else TENS[rest//10] + (' ' + ONES[rest%10] if rest%10 else '')
    words = tail if number < 100 else 'one hundred' + (' ' + tail if rest else '')
    NUMBERS[words] = number
    if number > 100:
        NUMBERS['one hundred and ' + tail] = number

ALIASES = {
    'forward_cover': ('up',),
    'redo': ('redo', 're do'),
    'forward': ('forward', 'forwards', 'front', 'ahead', 'straight', 'go forward', 'move forward', 'go straight', 'move ahead'),
    'back': ('back', 'backward', 'backwards', 'reverse', 'go back', 'move back', 'go backward', 'move backward', 'back up'),
    'left': ('left', 'turn left', 'go left', 'side left', 'left side', 'rotate left', 'spin left'),
    'right': ('right', 'turn right', 'go right', 'side right', 'right side', 'rotate right', 'spin right'),
    'stop': ('stop', 'halt', 'pause', 'freeze', 'brake', 'emergency stop'),
    'flip': ('flip', 'front flip', 'flipper score'),
    'front_home': ('front home', 'flipper home', 'lower flipper'),
    'tap': ('tap', 'front tap'),
    'jitter': ('jitter', 'jitter flip'),
    'cover_score': ('cover score', 'platform score'),
    'cover_home': ('cover home', 'platform home'),
    'servo_up': ('servo up', 'cover up', 'flap up', 'raise cover', 'raise flap'),
    'servo_down': ('servo down', 'cover down', 'flap down', 'lower cover', 'lower flap'),
}

def parse(text):
    if not isinstance(text, str) or len(text) > 160:
        return None
    phrase = text.lower().strip().rstrip('.!?')
    phrase = re.sub(r'(?<=[a-z])-(?=[a-z])', ' ', phrase)
    phrase = ' '.join(phrase.split())
    phrase = re.sub(r'^please ', '', phrase)
    def number(word):
        word=word.strip()
        if re.fullmatch(r'(?:\d+(?:\.\d+)?|\.\d+)',word):return float(word)
        return .5 if word in ('half','half a') else NUMBERS.get(word)
    # F1/B1 are half-second steps. Explicit turn numbers are seconds.
    short_drive=re.fullmatch(r'([fb])\s*(\d{1,2})',phrase)
    if short_drive:
        seconds=int(short_drive[2])*.5
        return Command('forward' if short_drive[1]=='f' else 'back',duration=seconds) if .1<=seconds<=5 else None
    timed_turn=re.fullmatch(r'([lr])\s*(\d+(?:\.\d+)?|\.\d+)(?:\s*(?:degrees?|deg)\s*(.+))?',phrase)
    if timed_turn:
        seconds=float(timed_turn[2]);angle=number(timed_turn[3]) if timed_turn[3] else 15
        if .1<=seconds<=5 and angle is not None and 1<=angle<=180:
            return Command('turn',angle if timed_turn[1]=='l' else -angle,seconds)
        return None
    timed_word=re.fullmatch(r'(forward|forwards|back|backward|backwards|left|right) (.+?) seconds?(?:\s*(?:degrees?|deg)\s*(.+))?',phrase)
    if timed_word:
        seconds=number(timed_word[2]);angle=number(timed_word[3]) if timed_word[3] else 15
        if seconds is None or not .1<=seconds<=5:return None
        if timed_word[1] in ('left','right'):
            if angle is None or not 1<=angle<=180:return None
            return Command('turn',angle if timed_word[1]=='left' else -angle,seconds)
        return Command('forward' if timed_word[1] in ('forward','forwards') else 'back',duration=seconds)
    spoken_letter=re.fullmatch(r'([fblr]) (.+?)(?:\s+(?:degrees?|deg)\s+(.+))?',phrase)
    if spoken_letter:
        amount=number(spoken_letter[2])
        if spoken_letter[1] in ('f','b'):
            if amount is not None and float(amount).is_integer():
                seconds=amount*.5
                if .1<=seconds<=5:return Command('forward' if spoken_letter[1]=='f' else 'back',duration=seconds)
        else:
            angle=number(spoken_letter[3]) if spoken_letter[3] else 15
            if amount is not None and .1<=amount<=5 and angle is not None and 1<=angle<=180:
                return Command('turn',angle if spoken_letter[1]=='l' else -angle,amount)
        return None
    phrase = re.sub(r'^(robot|bot) ', '', phrase)
    phrase = re.sub(r'^please ', '', phrase)
    letter=re.fullmatch(r'(?:letter )?([fblruds])',phrase)
    if letter:
        labels={'f':'forward','b':'back','l':'left','r':'right','u':'servo up','d':'servo down','s':'stop'}
        phrase=labels[letter[1]]
    # Whole phrases only: never execute words found inside a sentence.
    for kind, aliases in ALIASES.items():
        if phrase in aliases:
            if kind == 'left': return Command('turn', 15, 1.)
            if kind == 'right': return Command('turn', -15, 1.)
            return Command(kind)
    match = re.fullmatch(r'(?:(?:turn|go|rotate|spin) )?(left|right) (.+?)(?: degrees?)?', phrase)
    if match:
        number = match[2]
        angle = int(number) if re.fullmatch(r'\d{1,3}', number) else NUMBERS.get(number)
        if angle is not None and 1 <= angle <= 180:
            return Command('turn', angle if match[1] == 'left' else -angle)
    return None

def describe(command):
    if command.kind=='redo':return 'P4=180 / P9=0, wait 1s, then P4=0 / P9=180'
    if command.kind=='forward_cover':return 'Forward 1s, stop, then P4=0 degrees / P9=180 degrees'
    if command.kind == 'turn':
        if command.duration is not None:
            return f'{"Left" if command.value>0 else "Right"} for {command.duration:g}s; {abs(command.value):g} degrees requested (unmeasured)'
        return f'{"Left" if command.value > 0 else "Right"} {abs(command.value):g} degrees'
    if command.duration is not None:return f'{command.kind.capitalize()} for {command.duration:g}s'
    return command.kind.replace('_', ' ').capitalize()
