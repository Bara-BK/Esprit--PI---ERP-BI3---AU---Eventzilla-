with open('/app/app.py', 'r', encoding='utf-8') as f:
    content = f.read()

# Force polling mode
old = 'logger=True, engineio_logger=True)'
new = 'logger=True, engineio_logger=True, allow_upgrades=False)'
content = content.replace(old, new)

with open('/app/app.py', 'w', encoding='utf-8') as f:
    f.write(content)
print('OK - polling mode forced')
