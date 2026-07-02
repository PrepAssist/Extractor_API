import os
import cv2
import numpy as np
from rapidocr_onnxruntime import RapidOCR

# create a dummy image with some text using OpenCV
img = np.zeros((200, 400, 3), dtype=np.uint8)
cv2.putText(img, 'Hello World', (50, 100), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
cv2.imwrite('dummy_text.jpg', img)

engine = RapidOCR()
result, elapse = engine('dummy_text.jpg')
print("Result type:", type(result))
if result:
    print("First item:", result[0])
