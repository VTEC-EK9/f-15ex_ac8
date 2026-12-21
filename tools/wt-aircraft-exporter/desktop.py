"""Small desktop front end for the standalone source and Blender exporter."""
import os
from pathlib import Path
from queue import Empty, Queue
import re
import subprocess
import sys
from threading import Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from app import ROOT, index


def launch():
    window = tk.Tk()
    window.title('WT Aircraft Exporter')
    window.geometry('830x510')
    window.columnconfigure(1, weight=1)
    window.rowconfigure(4, weight=1)
    unit, work, local = (tk.StringVar() for _ in range(3))
    ttk.Label(window, text='Aircraft resource ID').grid(row=0, column=0, sticky='w', padx=10, pady=6)
    picker = ttk.Combobox(window, textvariable=unit)
    picker.grid(row=0, column=1, sticky='ew')
    for row, caption, value in ((1, 'Aircraft work folder', work), (2, 'Local WT source (optional)', local)):
        ttk.Label(window, text=caption).grid(row=row, column=0, sticky='w', padx=10, pady=6)
        ttk.Entry(window, textvariable=value).grid(row=row, column=1, sticky='ew')
        ttk.Button(window, text='Browse…', command=lambda val=value: browse(val)).grid(row=row, column=2, padx=10)
    actions = ttk.Frame(window)
    actions.grid(row=3, column=0, columnspan=3, sticky='w', padx=10, pady=10)
    log = tk.Text(window, wrap='word', state='disabled')
    log.grid(row=4, column=0, columnspan=3, sticky='nsew', padx=10, pady=(0, 10))
    messages = Queue()
    buttons = []

    def browse(value):
        selection = filedialog.askdirectory()
        if selection:
            value.set(selection)

    def work_path():
        selection = unit.get().strip()
        if not re.fullmatch(r'[a-z0-9_]+', selection):
            messagebox.showerror('Aircraft', 'Choose a War Thunder resource ID first.')
            return None
        return Path(work.get()).resolve() if work.get() else ROOT / 'imports' / selection

    def refresh_picker():
        _, data = index()
        picker['values'] = [row['unit'] for row in data['aircraft']] if data else []

    def run(*args):
        for button in buttons:
            button.state(['disabled'])

        def worker():
            try:
                with subprocess.Popen([sys.executable, '-u', str(ROOT / 'app.py'), *args], cwd=ROOT,
                                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                      encoding='utf-8', errors='replace', creationflags=subprocess.CREATE_NO_WINDOW) as proc:
                    for line in proc.stdout:
                        messages.put(('line', line))
                    messages.put(('line', f'Finished with exit code {proc.wait()}.\n'))
            except OSError as error:
                messages.put(('line', f'{error}\n'))
            finally:
                messages.put(('done', ''))

        Thread(target=worker, daemon=True).start()

    def export():
        folder = work_path()
        if folder is not None:
            work.set(str(folder))
            extra = ['--local-source', local.get()] if local.get() else []
            run('export', unit.get().strip(), '--work', str(folder), *extra)

    def open_blender():
        folder = work_path()
        if folder is not None:
            run('blender', str(folder))

    def open_folder():
        folder = work_path()
        if folder is not None and folder.is_dir():
            os.startfile(folder)

    def poll():
        while True:
            try:
                kind, value = messages.get_nowait()
            except Empty:
                break
            if kind == 'line':
                log.configure(state='normal')
                log.insert('end', value)
                log.see('end')
                log.configure(state='disabled')
            else:
                for button in buttons:
                    button.state(['!disabled'])
                refresh_picker()
        window.after(100, poll)

    for caption, action in (('Refresh list', lambda: run('refresh')), ('Export aircraft', export),
                            ('Open in Blender', open_blender), ('Open work folder', open_folder)):
        button = ttk.Button(actions, text=caption, command=action)
        button.pack(side='left', padx=(0, 8))
        buttons.append(button)
    refresh_picker()
    poll()
    window.mainloop()
