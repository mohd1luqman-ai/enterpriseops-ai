"""Initialize a separate local demo with randomly generated credentials."""
import secrets, shutil
from pathlib import Path
from caredesk.database import CareDeskDB
from caredesk.security import generate_totp_secret,hash_password

def setup(path, uid='USR-007'):
    with Path(path).open('xb') as dest, open('data/caredesk_v31.db','rb') as src:
        shutil.copyfileobj(src,dest)
    db = CareDeskDB(path)
    conn = db.connect()
    try:
        pw, otp = secrets.token_urlsafe(18), generate_totp_secret()
        with conn:
            username = conn.execute('SELECT username FROM users WHERE user_id=?',(uid,)).fetchone()[0]
            conn.execute('UPDATE users SET password_hash=?,password_salt=?,totp_secret=?,active=1 WHERE user_id=?',
                         (*hash_password(pw),otp,uid))
            db.append_audit(conn,uid,'DEMO_INIT','user',uid,{})
        return username,pw,otp
    finally:
        conn.close()

if __name__=='__main__':
    name,pw,secret=setup('data/local.db')
    print('Private local login', name, pw, 'Authenticator setup key',secret)
