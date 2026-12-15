from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from reportlab.lib.units import inch

pdf_filename = "Web_Dev_1st_Sem_Exam_Guide.pdf"
c = canvas.Canvas(pdf_filename, pagesize=letter)
width, height = letter

margin = 0.75 * inch
y = height - margin

def draw_line(text, font="Helvetica", size=10, leading=14):
    global y
    if y < margin + 20:
        c.showPage()
        y = height - margin
    c.setFont(font, size)
    # Simple text wrapping
    max_width = width - 2 * margin
    words = text.split(" ")
    line = ""
    for w in words:
        test_line = (line + " " + w).strip()
        if c.stringWidth(test_line, font, size) <= max_width:
            line = test_line
        else:
            c.drawString(margin, y, line)
            y -= leading
            line = w
            if y < margin + 20:
                c.showPage()
                y = height - margin
                c.setFont(font, size)
    if line:
        c.drawString(margin, y, line)
        y -= leading

draw_line("1st Semester Web Development End-Sem Revision Guide", font="Helvetica-Bold", size=16, leading=22)
draw_line("Exam Prep Outline (HTML, CSS & Core Web Concepts - Low/No JS Focus)", font="Helvetica-Oblique", size=10, leading=16)
y -= 6

sections = [
    ("1. HTML Fundamentals & Structure", [
        "<!DOCTYPE html>: Declares HTML5 document type so browsers render in standards mode.",
        "Semantic vs. Non-Semantic Tags: Semantic tags like <header>, <nav>, <main>, <article>, <section>, <footer> give clear meaning to structure and accessibility; <div> and <span> are generic containers.",
        "Forms & Inputs: <form> groups controls; <label for='...'> connects text to an input's id; common inputs include text, email, password, number, radio, checkbox, and <button type='submit'>.",
        "Lists, Links & Media: <ul> (bulleted), <ol> (numbered), <a href='...'> for links, and <img src='...' alt='...'> where alt provides fallback text."
    ]),
    ("2. CSS Styling, Box Model & Layout", [
        "Ways to Apply CSS: Inline (style attribute), Internal (<style> in <head>), and External (<link rel='stylesheet' href='...'>).",
        "Selectors & Specificity: Element (p), Class (.card), ID (#main). ID overrides class, which overrides element; inline styles override external rules unless !important is used.",
        "The CSS Box Model: Content -> Padding (inner space) -> Border (outline) -> Margin (outer space). With box-sizing: border-box, width includes content, padding, and border.",
        "Flexbox & Grid: Flexbox aligns items along a single row or column; CSS Grid handles two-dimensional rows and columns.",
        "Responsive Design: Use relative units (%, rem, em, vw/vh), viewport meta tag, and @media queries for smaller screens."
    ]),
    ("3. How the Web Works & Core Concepts", [
        "Client-Server Model: Browser (client) sends an HTTP/HTTPS request to a server, which returns HTML, CSS, assets, or status codes (like 200 OK or 404 Not Found).",
        "URLs, DNS & Hosting: Domain names resolve via DNS to server IP addresses; static sites host HTML/CSS/asset files directly.",
        "Accessibility & SEO Basics: Proper heading hierarchy (<h1> to <h6>), descriptive alt text, labeled form inputs, and clean semantic structure."
    ]),
    ("4. Quick Exam Practice Questions & Short Answers", [
        "Q1: Difference between margin and padding? A: Padding is space inside the border around content; margin is space outside the border separating elements.",
        "Q2: Why use semantic HTML tags instead of only <div>? A: Better readability, accessibility for screen readers, and clearer document structure.",
        "Q3: How do you link an external CSS file? A: Add <link rel=\"stylesheet\" href=\"styles.css\"> inside <head>.",
        "Q4: What does <label for=\"nameInput\"> do? A: Links the label to the input with id=\"nameInput\" so clicking the label focuses the input."
    ]),
    ("5. Last-Minute Revision Checklist", [
        "Review basic HTML boilerplate and closing tags.",
        "Practice box model calculations and class vs. ID selector priority.",
        "Memorize key differences between Flexbox and Grid.",
        "Keep answers clear, structured, and supported by examples when possible."
    ])
]

for title, bullets in sections:
    draw_line(title, font="Helvetica-Bold", size=12, leading=18)
    for b in bullets:
        draw_line("• " + b, font="Helvetica", size=10, leading=14)
    y -= 6

c.save()
print("Saved PDF successfully:", pdf_filename)
