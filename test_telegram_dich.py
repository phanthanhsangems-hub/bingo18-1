"""P308: TelegramBot ghi lại bot/chat mà tin thực sự tới (che bớt chat_id)."""
import os, sys
os.environ['TELEGRAM_BOT_TOKEN'] = 'x'
os.environ['TELEGRAM_CHAT_ID'] = 'x'
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import telegram_bot as TB


class R:
    ok = True
    def json(self):
        return {'ok': True, 'result': {'message_id': 7, 'from': {'username': 'abc_bot'},
                                       'chat': {'id': -1001234567, 'type': 'group'}}}


TB.requests.post = lambda *a, **k: R()
b = TB.TelegramBot()
assert b.send_message('hi') is True
assert b.last_dest == {'bot': 'abc_bot', 'chat_id': '***4567', 'chat_type': 'group', 'message_id': 7}, b.last_dest
print("DAT: 2   HONG: 0")
