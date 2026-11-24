from pathlib import Path
from PIL import Image, ImageDraw
import pypdfium2 as pdfium
for book,f in enumerate(sorted(Path('private/input').glob('*.pdf'))):
    doc=pdfium.PdfDocument(f)
    pages=[4,8,12,16,24,40,len(doc)//2,len(doc)-4,len(doc)-1]
    sheet=Image.new('RGB',(1080,1500),'white')
    for j,n in enumerate(pages):
        page=doc[n-1]
        img=page.render(scale=1).to_pil().convert('RGB')
        img.thumbnail((355,470))
        x,y=j%3*360,j//3*500
        sheet.paste(img,(x,y+20))
        ImageDraw.Draw(sheet).text((x+5,y),str(n),fill='black')
        page.close()
    sheet.save(f'private/work/contact{book}.jpg')
