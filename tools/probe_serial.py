from mpremote.transport_serial import SerialTransport

t = SerialTransport("COM3", baudrate=115200)
t.enter_raw_repl(soft_reset=True)
t.use_raw_paste = False

tests = [
    b'print("import sys here")',      # does the WORD import survive in a string?
    b"print(1 if 1 else 2)",          # if as expression
    b"print(sum([i for i in range(3)]))",  # for as comprehension
    b"import sys",                     # keyword-led statement
    b"y=__import__('sys')\nprint(y)\n",  # import via function
]
for code in tests:
    try:
        r, e = t.exec_raw(code)
        if e:
            print(repr(code), "=> ERR:", e.replace(b"\r\n", b" | "))
        else:
            print(repr(code), "=> OK:", r.strip())
    except Exception as ex:
        print(repr(code), "EXC", ex)
        t.enter_raw_repl(soft_reset=False)
        t.use_raw_paste = False

t.exit_raw_repl()
t.close()
