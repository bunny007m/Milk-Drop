"""Local-only desktop setup for Milk Drop's Razorpay sandbox. No secrets in logs."""
import os
from pathlib import Path
import re
import tempfile
import requests

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / '.env.razorpay-test'

def verify_and_save(key, secret, destination=CONFIG):
    if not re.fullmatch(r'rzp_test_[A-Za-z0-9]+',key) or not re.fullmatch(r'[!-~]{8,240}',secret):
        return 'Enter a test Key ID and its matching Key Secret.'
    if secret.startswith('rzp_') or secret == key:
        return 'The secret is different from the Key ID.'
    try:
        r=requests.post('https://api.razorpay.com/v1/orders',
            auth=(key,secret),json={'amount':4900,'currency':'INR'},
            timeout=12,allow_redirects=False)
        if r.status_code in (401,403):
            return 'Razorpay denied access. Check the test key pair and account permissions.'
        if r.status_code!=200:
            return 'Razorpay did not accept the test order. No keys saved.'
        result=r.json()
        if not (isinstance(result,dict) and result.get('status')=='created' and
                result.get('amount')==4900 and result.get('currency')=='INR'
                and re.fullmatch(r'order_[a-zA-Z0-9]+',str(result.get('id','')))):
            return 'Unexpected order response. No keys saved.'
    except (requests.RequestException,ValueError):
        return 'Unable to verify with Razorpay. Check your connection.'
    temp=None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent,prefix='.env.',mode='w',delete=False) as out:
            temp=Path(out.name)
            out.write(f'RAZORPAY_KEY_ID={key}\nRAZORPAY_KEY_SECRET={secret}\n')
        os.replace(temp,destination)
    except OSError:
        return 'Unable to save the local configuration. Check folder permissions.'
    finally:
        if temp is not None:temp.unlink(missing_ok=True)
    return None

def main():
    import tkinter as tk
    from tkinter import ttk
    from threading import Thread
    from queue import Queue, Empty
    from razorpay_test import main as start_server
    win=tk.Tk()
    win.title('Milk Drop • Razorpay Test Mode')
    win.resizable(False,False)
    base=ttk.Frame(win,padding=24)
    base.pack(fill='both',expand=True)
    def label(text,**props):
        item=ttk.Label(base,text=text,wraplength=420,justify='left',**props)
        item.pack(anchor='w',pady=(0,9))
        return item
    label('Milk Drop  /  Razorpay Test Mode',font=('Sans',15,'bold'),foreground='#176048')
    label('Test Key ID')
    key=ttk.Entry(base,width=46)
    key.pack(fill='x',pady=(0,14))
    if CONFIG.is_file():
        for line in CONFIG.read_text(encoding='utf-8-sig').splitlines():
            name,_,value=line.partition('=')
            if name.strip()=='RAZORPAY_KEY_ID' and value.strip().startswith('rzp_test_'):
                key.insert(0,value.strip())
                break
    label('Key Secret')
    secret=ttk.Entry(base,width=46,show='•',exportselection=False)
    secret.pack(fill='x',pady=(0,14))
    label('Verify creates a ₹49 test order with Razorpay. No money moves. A verified pair is saved only in this project’s private settings and starts the test server on port 5051.')
    status=label('',foreground='#A0312A')
    results=Queue()
    def check_done():
        try: error=results.get_nowait()
        except Empty:
            win.after(120,check_done)
            return
        if error:
            status.config(text=error)
            for field in (button,key,secret):field.config(state='normal')
            secret.focus_set()
        else:
            win.destroy()
            print('Razorpay test order verified. Test keys saved.',flush=True)
            start_server(use_gateway=True)
    def submit():
        pair=(key.get().strip(),secret.get().strip())
        for field in (button,key,secret):field.config(state='disabled')
        status.config(text='Verifying test order…')
        Thread(target=lambda:results.put(verify_and_save(*pair)),daemon=True).start()
        win.after(120,check_done)
    button=ttk.Button(base,text='Verify and save test keys',command=submit)
    button.pack(fill='x',ipady=5)
    win.update_idletasks()
    win.geometry('+%d+%d'%((win.winfo_screenwidth()-win.winfo_width())//2,(win.winfo_screenheight()-win.winfo_height())//2))
    win.lift()
    secret.focus_set()
    win.mainloop()

if __name__=='__main__':
    main()
