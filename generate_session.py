"""
Interactive Telegram Session String Generator.
Run this script locally to generate your TG_SESSION_STRING.
"""
from telethon.sync import TelegramClient
from telethon.sessions import StringSession

print("=" * 60)
print("  TELEGRAM STRING SESSION GENERATOR FOR COACHING APP")
print("=" * 60)
print("my.telegram.org par jakar apna API_ID aur API_HASH nikalein.\n")

api_id_input = input("Enter TG_API_ID: ").strip()
api_hash_input = input("Enter TG_API_HASH: ").strip()

if not api_id_input or not api_hash_input:
    print("❌ API_ID and API_HASH are required!")
    exit(1)

api_id = int(api_id_input)
api_hash = api_hash_input

with TelegramClient(StringSession(), api_id, api_hash) as client:
    session_str = client.session.save()
    print("\n" + "=" * 60)
    print("✅ SUCCESS! Aapka TG_SESSION_STRING tayyar hai:\n")
    print(session_str)
    print("\n" + "=" * 60)
    print("Isko copy karke apne .env ya Render/Heroku environment variables me daalein.")
    print("DHYAN DEIN: Is Telegram account ko aapke saare coaching channels me ADMIN banayein!")
