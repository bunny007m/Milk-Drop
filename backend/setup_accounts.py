"""Generate local trial logins. Keep the resulting private file out of source control."""
import os,secrets,json
names={'admin':'App admin','farm':'Society owner','driver':'Delivery staff'}
names.update(zip('abcdef',['Meera Shah · 12 Oak Lane','Arjun Patel · 8 Park Road','Kavya Rao · 6 Lake View','Dev Singh · 2 Hill Lane','Nisha Das · 31 Park Road','Ravi Kumar · 9 Oak Lane']))
with open('accounts.json','x',opener=lambda p,flags:os.open(p,flags,0o600)) as out:
    json.dump({uid:[name,secrets.token_urlsafe(12)] for uid,name in names.items()},out,indent=2,ensure_ascii=False)
