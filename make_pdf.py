import fitz
doc = fitz.open()
page = doc.new_page()
page.insert_text((50, 50), "Current Affairs 2024: The capital of France is Paris. The capital of Japan is Tokyo. Water boils at 100 degrees Celsius.")
doc.save("1_current_affairs.pdf")
doc.close()
