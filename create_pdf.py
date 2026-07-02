from reportlab.pdfgen import canvas
c = canvas.Canvas("test.pdf")
c.drawString(100, 750, "This is a test PDF for the quiz generator.")
c.save()
