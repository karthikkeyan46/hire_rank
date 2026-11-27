# Fixed ATS app (only changes: improved roadmap generation and roadmap action logic)
# Drop this file in place of your current one (replaces previous version).
# I preserved your original structure and only adjusted the roadmap-related parts so the roadmap is meaningful
# and always displays correctly.

import customtkinter as ctk
import fitz
from tkinter import filedialog, messagebox, simpledialog
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import re
import webbrowser
from PIL import Image, ImageTk
import urllib.request
import io
import threading
import sqlite3
import csv
import os
import datetime

# ChatGPT popup window class (unchanged)
class ChatGPTPopup(ctk.CTkToplevel):
    def __init__(self, master=None):
        super().__init__(master)
        self.title("Chat with ChatGPT")
        self.geometry("400x500")

        self.chat_display = ctk.CTkTextbox(self, state="disabled")
        self.chat_display.pack(fill="both", expand=True, padx=10, pady=(10, 5))

        self.user_input = ctk.CTkEntry(self)
        self.user_input.pack(fill="x", padx=10, pady=(5, 10))
        self.user_input.bind("<Return>", self.send_message)

    def send_message(self, event=None):
        message = self.user_input.get()
        if message:
            self.display_message("You", message)
            self.user_input.delete(0, "end")
            threading.Thread(target=self.fake_response, args=(message,), daemon=True).start()

    def display_message(self, sender, message):
        self.chat_display.configure(state="normal")
        self.chat_display.insert("end", f"{sender}: {message}\n\n")
        self.chat_display.configure(state="disabled")
        self.chat_display.see("end")

    def fake_response(self, message):
        import time
        time.sleep(1.2)
        response = self.generate_fake_response(message)
        self.display_message("ChatGPT", response)

    def generate_fake_response(self, message):
        msg = message.lower()
        app = self.master

        resume = app.resume_text.strip()
        jd = app.jd_text.strip() if hasattr(app, "jd_text") else ""

        if not resume:
            return "Please upload your resume first so I can analyze it."

        if not jd:
            return "Please paste the Job Description so I can compare your resume."

        score = calculate_similarity(resume, jd)
        missing = find_missing_keywords(resume, jd)
        skills = extract_skills(resume)
        info = extract_raw_info_from_pdf(app.resume_path)
        fmt = ats_format_score(info)

        if "score" in msg or "ats" in msg:
            return (
                f"Your ATS Match Score is {score}%\n"
                f"Your Format Score is {fmt}%\n\n"
                f"Top missing keywords:\n{', '.join(missing[:10])}"
            )

        if "missing" in msg or "keyword" in msg:
            return "Missing keywords:\n" + ", ".join(missing[:15])

        if "skills" in msg:
            return "Skills found in resume:\n" + ", ".join(skills)

        if "roadmap" in msg or "learn" in msg:
            return generate_learning_roadmap(missing[:6], 30)

        if "interview" in msg:
            qs = generate_interview_questions(skills, 5)
            return "\n\n".join(qs[:6])

        if "format" in msg:
            return (
                f"Your resume format score is {fmt}%.\n\n"
                "Suggestions:\n"
                "- Avoid tables & images\n"
                "- Keep resume within 2 pages\n"
                "- Use bullet points"
            )

        return (
            "I can help you with:\n"
            "- ATS Score\n"
            "- Missing Skills\n"
            "- Learning Roadmap\n"
            "- Interview Questions\n"
            "- Resume Format\n\n"
            "Try asking:\n"
            "• What is my ATS score?\n"
            "• What skills are missing?\n"
            "• Generate roadmap\n"
            "• Interview questions"
        )

# --- Utility functions ---
def extract_text_from_pdf(file_path):
    try:
        doc = fitz.open(file_path)
        text = "".join(page.get_text() for page in doc)
        return text.lower()
    except Exception:
        return ""

def extract_raw_info_from_pdf(file_path):
    """Return dict with text, num_pages, num_images"""
    info = {"text": "", "pages": 0, "images": 0}
    try:
        doc = fitz.open(file_path)
        info["pages"] = doc.page_count
        images = 0
        full_text = []
        for page in doc:
            full_text.append(page.get_text())
            images += len(page.get_images(full=True))
        info["text"] = "".join(full_text).lower()
        info["images"] = images
    except Exception:
        pass
    return info

# =====================================================================
# FIX 1: extract_candidate_info_from_pdf
# Properly parses Name, Email, Phone, Skills, Experience from a PDF resume
# =====================================================================
def extract_candidate_info_from_pdf(file_path):
    """
    Extract structured candidate info from a resume PDF.
    Returns dict with: name, email, phone, skills, experience
    """
    info = {"name": "", "email": "", "phone": "", "skills": [], "experience": 0.0}
    try:
        doc = fitz.open(file_path)
        full_text = "".join(page.get_text() for page in doc)
        lines = [l.strip() for l in full_text.splitlines() if l.strip()]

        # --- Email ---
        email_match = re.search(r'[\w.\-+]+@[\w.\-]+\.[a-zA-Z]{2,}', full_text)
        if email_match:
            info["email"] = email_match.group(0).strip()

        # --- Phone (Indian & international formats) ---
        phone_match = re.search(
            r'(\+?\d[\d\s\-().]{7,}\d)',
            full_text
        )
        if phone_match:
            raw_phone = re.sub(r'[\s\-().]', '', phone_match.group(0))
            # keep only digits and leading +
            cleaned = re.sub(r'[^\d+]', '', raw_phone)
            if len(cleaned) >= 10:
                info["phone"] = phone_match.group(0).strip()

        # --- Name: first non-empty line that is NOT email/phone/URL/keyword ---
        skip_keywords = {
            "resume", "curriculum", "vitae", "cv", "profile", "objective",
            "summary", "education", "experience", "skills", "contact",
            "address", "email", "phone", "mobile", "linkedin", "github",
            "name", "declaration", "references"
        }
        for line in lines[:15]:
            line_clean = line.strip()
            if not line_clean:
                continue
            if re.search(r'@|http|www\.|\d{7,}', line_clean):
                continue
            if line_clean.lower() in skip_keywords:
                continue
            if len(line_clean.split()) < 2 or len(line_clean.split()) > 6:
                continue
            if re.match(r'^[A-Za-z][A-Za-z .]+$', line_clean):
                info["name"] = line_clean
                break

        # --- Skills ---
        info["skills"] = extract_skills(full_text.lower())

        # --- Experience (years) ---
        # Look for patterns like "3 years", "3.5 years", "3+ years"
        exp_matches = re.findall(
            r'(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)(?:\s+of)?\s+(?:experience|exp)',
            full_text, re.IGNORECASE
        )
        if exp_matches:
            info["experience"] = float(exp_matches[0])
        else:
            # Try to infer from date ranges like "2019 - 2023" or "Jan 2020 – Mar 2024"
            year_ranges = re.findall(r'\b(20\d{2})\b.*?\b(20\d{2})\b', full_text)
            if year_ranges:
                total = sum(int(y2) - int(y1) for y1, y2 in year_ranges if int(y2) > int(y1))
                info["experience"] = round(total, 1)

    except Exception:
        pass
    return info
# =====================================================================
# END FIX 1
# =====================================================================

def calculate_similarity(resume_text, jd_text):
    try:
        vectorizer = TfidfVectorizer(stop_words="english")
        tfidf = vectorizer.fit_transform([resume_text, jd_text])
        similarity = cosine_similarity(tfidf[0:1], tfidf[1:2])
        return round(similarity[0][0] * 100, 2)
    except Exception:
        return 0.0

def extract_keywords(text):
    return set(re.findall(r'\b[a-zA-Z]{3,}\b', text.lower()))

def find_missing_keywords(resume_text, jd_text):
    return sorted(extract_keywords(jd_text) - extract_keywords(resume_text))

# Simple skills DB - can be extended
SKILLS_DB = [
    "python","java","c++","c","javascript","html","css","sql","nosql","mongodb","postgresql","mysql",
    "django","flask","react","angular","node","express","aws","azure","gcp","docker","kubernetes",
    "pandas","numpy","scikit","tensorflow","keras","machine learning","data science","excel","git",
    "rest","api","linux","bash","spring","hibernate","flutter","android","ios", "php", "ruby"
]

def extract_skills(text):
    found = []
    lower = text.lower()
    for skill in SKILLS_DB:
        if skill in lower:
            found.append(skill)
    return sorted(set(found))

def ats_format_score(info_dict):
    # Basic heuristic formatting score
    score = 100
    text = info_dict.get("text","")
    pages = info_dict.get("pages", 0)
    images = info_dict.get("images", 0)
    if len(text.strip()) < 400:
        score -= 30
    if pages > 3:
        score -= 10
    if images > 0:
        score -= 10
    # discourage tables (rudimentary)
    if "<table" in text or "table" in text[:2000]:
        score -= 10
    return max(score, 20)

# ---------------- FIXED: Better roadmap generator ----------------
def generate_learning_roadmap(missing_skills, days=30):
    missing_skills = list(dict.fromkeys(missing_skills))
    if not missing_skills:
        return "Your skills align well with the JD. Focus on projects, interview practice, and polishing your resume."

    roadmap_lines = []
    max_assign_days = min(days, len(missing_skills))
    for i in range(max_assign_days):
        skill = missing_skills[i]
        roadmap_lines.append(
            f"Day {i+1}: Learn basics of '{skill}'. (Spend 1-2 hours: read official docs, follow 1 tutorial, implement a tiny example)."
        )

    if len(missing_skills) > max_assign_days:
        remaining = missing_skills[max_assign_days:]
        roadmap_lines.append("")
        roadmap_lines.append(f"After Day {max_assign_days}: Continue with these remaining skills: {', '.join(remaining)}.")
        roadmap_lines.append("For each remaining skill, allocate 1-2 days: study + mini-exercise.")

    roadmap_lines.append("")
    roadmap_lines.append("Days 20-25: Build a mini-project incorporating several of the skills you've learned.")
    roadmap_lines.append("Days 26-30: Revise concepts, write clear bullet points for your resume about the project, and practice interview questions.")
    roadmap_lines.append("")
    roadmap_lines.append("General tips:")
    roadmap_lines.append("- Keep notes and code snippets in a public GitHub repo.")
    roadmap_lines.append("- Make sure your resume lists the new projects & skills clearly (use keywords from the JD).")
    roadmap_lines.append("- Practice 2-3 mock interviews focused on your project and the top 3 skills.")

    return "\n".join(roadmap_lines)
# ---------------- END FIX ------------------------------------------------

def generate_interview_questions(skills_list, top_n=5, mnc=None):
    questions = []

    hr_questions = [
        "Tell me about yourself and your projects.",
        "Why do you want this position?",
        "Describe a challenging problem you solved.",
        "How do you handle conflict in a team?",
        "Where do you see yourself in 5 years?",
        "Describe a time when you failed and how you handled it.",
        "What motivates you to do your best work?",
        "Give an example of a time you improved a process or system.",
        "How do you handle tight deadlines and pressure?",
        "Describe a time when you had to learn a new skill quickly.",
        "How do you prioritize tasks when working on multiple projects?",
        "Tell me about a time when you received critical feedback and how you handled it.",
        "Explain a time you took initiative to solve a problem proactively."
    ]
    questions.extend(hr_questions)

    psychological_questions = [
        "If you were the only person in a team who disagrees with a decision, what would you do?",
        "How do you handle failure under tight deadlines?",
        "Describe a situation where you had to work with someone difficult. How did you manage?",
        "What would you do if you realize a project you delivered has a serious flaw?",
        "If you are assigned multiple urgent tasks and can't complete all, how do you decide?",
        "Tell me about a time you were under extreme pressure and how you handled it.",
        "How do you react when your ideas are rejected in a team?",
        "What is your biggest weakness and how are you improving it?",
        "If you made a mistake that no one noticed, would you admit it?",
        "How do you handle criticism from a manager or peer?"
    ]
    questions.extend(psychological_questions)

    for skill in skills_list[:top_n]:
        s = skill.lower()
        if "python" in s:
            questions.extend([
                "Explain the difference between list, tuple, set, and dictionary in Python.",
                "What are Python decorators and how do you use them?",
                "How do you handle exceptions in Python? Show examples.",
                "Explain Python's memory management and garbage collection.",
                "Write a Python program to reverse a linked list and explain the time complexity.",
                "Design a Python program to process a large dataset efficiently.",
                "How would you debug a memory leak in a Python application?",
                "Explain how to implement caching for API responses in Python.",
                "Describe a project where you used Python for automation or data processing."
            ])
        elif any(db in s for db in ["sql", "mysql", "postgresql"]):
            questions.extend([
                "Write a SQL query to find duplicate rows based on a column.",
                "Explain indexes and when you would use them.",
                "What is normalization? Explain different normal forms.",
                "Write a query to join three tables and explain the join types.",
                "How do you optimize slow-running queries?",
                "Design a database schema for an e-commerce platform.",
                "Write a query to find the second highest salary in a table.",
                "Explain strategies for handling large datasets efficiently.",
                "Describe a project where you used SQL for reporting or analytics."
            ])
        elif any(fw in s for fw in ["react", "angular", "vue"]):
            questions.extend([
                "Explain the virtual DOM and how React updates the UI.",
                "What are React hooks? Examples of useState and useEffect.",
                "How does component state differ from props?",
                "Explain forms and validation handling in React.",
                "Design a dynamic dashboard that fetches live data from an API.",
                "How would you optimize a slow React application?",
                "Implement lazy loading for components in React.",
                "Describe a project where you built a complex front-end application."
            ])
        elif any(ml in s for ml in ["machine learning", "tensorflow", "keras", "scikit-learn"]):
            questions.extend([
                "Explain bias and variance. How do you handle overfitting?",
                "How do you evaluate the performance of a classification model?",
                "Explain cross-validation and its importance.",
                "Describe gradient descent and its variants.",
                "Design a recommendation system for an e-commerce platform.",
                "Deploy a trained ML model in production. Explain the steps.",
                "Handling imbalanced datasets in classification problems.",
                "Describe a real-world ML project you implemented end-to-end."
            ])
        elif any(dev in s for dev in ["docker", "kubernetes", "ci/cd", "jenkins"]):
            questions.extend([
                "What is a Docker container? Difference from a VM.",
                "Explain Docker images and layers.",
                "Design a microservices architecture using Docker and Kubernetes.",
                "How do you scale applications using Kubernetes?",
                "Implement rolling updates with zero downtime in Kubernetes.",
                "Describe a CI/CD pipeline setup you have implemented.",
                "Strategies for persistent storage in Kubernetes for stateful apps.",
                "How do you monitor and log Kubernetes clusters efficiently?"
            ])
        else:
            questions.extend([
                f"Explain the basics and applications of {skill}.",
                f"Design a small project using {skill} considering scalability and efficiency.",
                f"Describe a real-world problem solved using {skill}."
            ])

    if mnc:
        mnc_lower = mnc.lower()
        if "google" in mnc_lower:
            questions.extend([
                "How would you design a URL shortening service like TinyURL?",
                "Design a scalable search engine for billions of pages.",
                "Explain Google's MapReduce architecture.",
                "Describe a system design problem you solved and how you approached it.",
                "Implement an autocomplete feature efficiently."
            ])
        elif "amazon" in mnc_lower:
            questions.extend([
                "Design a recommendation system for millions of users.",
                "Explain a scenario where you improved system scalability and performance.",
                "How would you optimize a high-traffic e-commerce platform?",
                "Describe a time you automated a process to save time or cost.",
                "Explain handling large distributed databases efficiently."
            ])
        elif "microsoft" in mnc_lower:
            questions.extend([
                "Explain debugging strategies for multi-threaded applications.",
                "How do you ensure security in cloud-based apps?",
                "Describe your approach to designing scalable software systems.",
                "Explain implementing CI/CD pipelines for enterprise applications.",
                "Describe a time you contributed to improving software performance."
            ])
        elif any(t in mnc_lower for t in ["tcs", "infosys", "wipro"]):
            questions.extend([
                "Explain the SDLC process and your experience in agile methodology.",
                "Describe a project where you used enterprise technologies to solve a business problem.",
                "How do you ensure code quality and maintainability in large projects?",
                "Explain testing strategies you used for enterprise-level applications.",
                "Describe how you handled client requirements and delivered a solution."
            ])
        else:
            questions.append(f"What challenges do you foresee working at {mnc}, and how would you overcome them?")

    return questions

# Simple local SQLite storage for candidates and shortlist
DB_PATH = "ats_candidates.db"

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS candidates (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT,
                    email TEXT,
                    phone TEXT,
                    role TEXT,
                    score REAL,
                    skills TEXT,
                    experience REAL,
                    path TEXT,
                    uploaded_at TEXT
                )''')
    c.execute('''CREATE TABLE IF NOT EXISTS shortlist (
                    id INTEGER PRIMARY KEY,
                    note TEXT,
                    shortlisted_at TEXT
                )''')
    conn.commit()
    conn.close()

init_db()

# ========== THEME CONFIGURATION ==========
LIGHT_THEME = {
    "bg": "#f8fafc",
    "panel": "#e2e8f0",
    "text": "#111827",
    "button": "#2563eb",
    "hover": "#1e40af"
}

DARK_THEME = {
    "bg": "#0f172a",
    "panel": "#1e293b",
    "text": "#e5e7eb",
    "button": "#22c55e",
    "hover": "#16a34a"
}
# ==========================================

# --- Main ATSApp class (keeps structure, extends features) ---
class ATSApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("HireRank")
        self.geometry("1100x760")
        self.minsize(900, 650)
        self.configure(padx=20, pady=20)
        self.resume_text = ""
        self.resume_path = ""
        self.jd_text = ""
        self.candidates = []  # for multi-upload: list of dicts
        self.current_mode = "Fresher Mode"  # default

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")

        # Top frame (added mode option but structure preserved)
        self.top_frame = ctk.CTkFrame(self, height=50, fg_color="transparent")
        self.top_frame.pack(fill="x", side="top", pady=(0, 15))

        self.title_label = ctk.CTkLabel(self.top_frame, text="HireRank", font=ctk.CTkFont(size=20, weight="bold"))
        self.title_label.pack(side="left")

        # Mode option (HR / Fresher)
        self.mode_var = ctk.StringVar(value=self.current_mode)
        self.mode_menu = ctk.CTkOptionMenu(self.top_frame, values=["Fresher Mode","HR Mode"], variable=self.mode_var, command=self.on_mode_change)
        self.mode_menu.pack(side="right", padx=(10,0))

        self.theme_var = ctk.StringVar(value="dark")
        self.theme_switch = ctk.CTkSwitch(self.top_frame, text="", width=50, height=25, fg_color="#444", progress_color="#0a84ff",
                                          variable=self.theme_var, onvalue="light", offvalue="dark", command=self.toggle_theme)
        self.theme_switch.pack(side="right", padx=10)
        self.theme_label = ctk.CTkLabel(self.top_frame, text="Light", font=ctk.CTkFont(size=12))
        self.theme_label.pack(side="right")
        self.theme_var.trace_add("write", self.update_theme_label)

        # Content frame and panels (unchanged general layout)
        self.content_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.content_frame.pack(fill="both", expand=True)

        self.left_panel = ctk.CTkFrame(self.content_frame, width=500, corner_radius=12)
        self.left_panel.pack(side="left", fill="both", expand=False, padx=(0, 15), pady=10)

        self.right_panel = ctk.CTkFrame(self.content_frame, width=500, corner_radius=12)
        self.right_panel.pack(side="right", fill="both", expand=True, pady=10)

        # Left panel elements (preserve original controls, add new ones)
        self.upload_btn = ctk.CTkButton(self.left_panel, text="\U0001F4C4 Upload Resume (PDF)", command=self.upload_resume,
                                       corner_radius=10, height=40, font=ctk.CTkFont(size=14, weight="bold"))
        self.upload_btn.pack(pady=(20, 10), padx=20, fill="x")

        # Multi-upload for HR (initially hidden)
        self.multi_upload_btn = ctk.CTkButton(self.left_panel, text="\U0001F4C1 Upload Multiple Resumes (HR)", command=self.upload_multiple_resumes,
                                              corner_radius=10, height=40, font=ctk.CTkFont(size=13, weight="bold"))
        self.multi_upload_btn.pack(pady=6, padx=20, fill="x")
        # keep visible but will be disabled in Fresher mode
        # JD input
        self.jd_label = ctk.CTkLabel(self.left_panel, text="Paste Job Description Below:", font=ctk.CTkFont(size=14))
        self.jd_label.pack(anchor="w", padx=20, pady=(10, 5))

        self.jd_input = ctk.CTkTextbox(self.left_panel, height=160, width=460, corner_radius=8,
                                       font=ctk.CTkFont(size=13), border_width=0)
        self.jd_input.pack(padx=20, pady=(0, 15), fill="both")
        self.jd_input.insert("0.0", "Paste job description here...")

        def clear_placeholder(event):
            if self.jd_input.get("0.0", "end-1c") == "Paste job description here...":
                self.jd_input.delete("0.0", "end")

        def restore_placeholder(event):
            if self.jd_input.get("0.0", "end-1c").strip() == "":
                self.jd_input.insert("0.0", "Paste job description here...")

        self.jd_input.bind("<FocusIn>", clear_placeholder)
        self.jd_input.bind("<FocusOut>", restore_placeholder)

        # Buttons group: Check ATS score, Format Check, Generate Roadmap, Generate Questions
        self.check_score_btn = ctk.CTkButton(self.left_panel, text="Check ATS Score", command=self.start_ranking,
                                             corner_radius=10, height=40, font=ctk.CTkFont(size=14, weight="bold"))
        self.check_score_btn.pack(padx=20, pady=8, fill="x")

        self.format_check_btn = ctk.CTkButton(self.left_panel, text="Resume Format Check", command=self.run_format_check,
                                              corner_radius=10, height=38, font=ctk.CTkFont(size=13))
        self.format_check_btn.pack(padx=20, pady=6, fill="x")

        self.generate_roadmap_btn = ctk.CTkButton(self.left_panel, text="Generate Learning Roadmap", command=self.generate_roadmap_action,
                                                 corner_radius=10, height=38, font=ctk.CTkFont(size=13))
        self.generate_roadmap_btn.pack(padx=20, pady=6, fill="x")

        self.generate_questions_btn = ctk.CTkButton(self.left_panel, text="Generate Interview Questions", command=self.generate_questions_action,
                                                    corner_radius=10, height=38, font=ctk.CTkFont(size=13))
        self.generate_questions_btn.pack(padx=20, pady=6, fill="x")

        # HR-specific: show shortlist and export buttons
        control_frame = ctk.CTkFrame(self.left_panel, fg_color="transparent")
        control_frame.pack(side="bottom", fill="x", padx=20, pady=10)

        self.show_shortlist_btn = ctk.CTkButton(control_frame, text="Open Shortlist Manager", command=self.open_shortlist_manager,
                                                corner_radius=10, height=38, font=ctk.CTkFont(size=13))
        self.show_shortlist_btn.pack(side="left", expand=True, fill="x", padx=(0,6))

        self.export_shortlist_btn = ctk.CTkButton(
            control_frame,
            text="Export Selected as CSV",
            command=self.export_shortlist_csv,
            corner_radius=10,
            height=38,
            font=ctk.CTkFont(size=13)
        )
        self.export_shortlist_btn.pack(side="right", expand=True, fill="x", padx=(6,0))

        self.spinner = ctk.CTkProgressBar(self.left_panel, mode="indeterminate", corner_radius=10)

        # Right panel: keep score, progress, output and video elements
        self.score_label = ctk.CTkLabel(self.right_panel, text="", font=ctk.CTkFont(size=28, weight="bold"))
        self.score_label.pack(pady=(20, 10))

        self.score_progress = ctk.CTkProgressBar(self.right_panel, width=400, height=25, corner_radius=10)
        self.score_progress.set(0)
        self.score_progress.pack(pady=(0, 15))

        self.output_label = ctk.CTkLabel(self.right_panel, text="", wraplength=450, justify="left",
                                        font=ctk.CTkFont(size=14))
        self.output_label.pack(pady=(0, 10), padx=20)

        # Placeholders for thumbnail/button
        self.video_thumbnail_label = None
        self.video_button = None
        self.chat_popup = None

        # Chat button unchanged
        self.chat_button = ctk.CTkButton(self, text="\U0001F4AC", width=50, height=50, corner_radius=25,
                                         fg_color="#0a84ff", hover_color="#006fd6",
                                         font=ctk.CTkFont(size=22), command=self.show_chat_popup)
        self.chat_button.place(relx=1.0, rely=1.0, x=-20, y=-20, anchor="se")

        # Candidate list UI for HR (on right panel)
        self.hr_candidates_frame = ctk.CTkFrame(self.right_panel, corner_radius=8)

        # Set UI according to mode
        self.on_mode_change(self.current_mode)

    # --- Mode handling ---
    def on_mode_change(self, value):
        self.current_mode = value

        if value == "HR Mode":
            self.multi_upload_btn.configure(state="normal")
            self.show_shortlist_btn.configure(state="normal")
            self.generate_roadmap_btn.configure(state="disabled")
            self.generate_questions_btn.configure(state="disabled")
            self.format_check_btn.configure(state="normal")

            self.score_label.pack_forget()
            self.score_progress.pack_forget()
            self.output_label.pack_forget()

            self.hr_candidates_frame.pack(fill="both", expand=True, padx=20, pady=10)

            if not hasattr(self, "hr_listbox"):
                self.hr_listbox = ctk.CTkScrollableFrame(self.hr_candidates_frame, corner_radius=8)
                self.hr_listbox.pack(fill="both", expand=True, padx=10, pady=10)

            self.update_hr_candidate_display()

        else:  # Fresher Mode
            self.multi_upload_btn.configure(state="disabled")
            self.show_shortlist_btn.configure(state="normal")
            self.generate_roadmap_btn.configure(state="normal")
            self.generate_questions_btn.configure(state="normal")
            self.format_check_btn.configure(state="normal")

            self.hr_candidates_frame.pack_forget()

            self.score_label.pack(pady=(20, 10))
            self.score_progress.pack(pady=(0, 15))
            self.output_label.pack(pady=(0, 10), padx=20)

    # --- Theme helpers ---
    def update_theme_label(self, *args):
        self.theme_label.configure(text="Light" if self.theme_var.get() == "light" else "Dark")

    def toggle_theme(self):
        ctk.set_appearance_mode(self.theme_var.get())

    # --- Chat popup ---
    def show_chat_popup(self):
        if self.chat_popup and self.chat_popup.winfo_exists():
            self.chat_popup.focus()
        else:
            self.chat_popup = ChatGPTPopup(self)
            self.chat_popup.grab_set()

    # --- Resume upload (single) ---
    def upload_resume(self):
        path = filedialog.askopenfilename(filetypes=[("PDF files", "*.pdf")])
        if path:
            self.resume_path = path
            self.resume_text = extract_text_from_pdf(path)

            self.right_panel.pack_forget()
            self.right_panel.pack(side="right", fill="both", expand=True, pady=10)

            self.output_label.configure(
                text="✅ Resume uploaded successfully.\nNow click 'Check ATS Score'"
            )

            self.score_label.configure(text="")
            self.score_progress.set(0)

            if self.video_thumbnail_label:
                self.video_thumbnail_label.destroy()
                self.video_thumbnail_label = None

            if self.video_button:
                self.video_button.destroy()
                self.video_button = None

    # --- Multi-resume upload for HR ---
    def upload_multiple_resumes(self):
        paths = filedialog.askopenfilenames(filetypes=[("PDF files", "*.pdf")])
        if not paths:
            return
        jd_text = self.jd_input.get("1.0", "end").lower().strip()
        if not jd_text or jd_text == "paste job description here...":
            messagebox.showerror("Job Description Needed", "Please enter the job description before uploading multiple resumes.")
            return

        # Disable button while processing to prevent double-clicks freezing UI
        self.multi_upload_btn.configure(state="disabled")
        self.spinner.pack(pady=10, padx=20, fill="x")
        self.spinner.start()

        # All heavy work runs in background thread - UI stays responsive
        threading.Thread(
            target=self._process_multiple_resumes,
            args=(paths, jd_text),
            daemon=True
        ).start()

    def _process_multiple_resumes(self, paths, jd_text):
        processed = []
        total = len(paths)

        # Use ONE DB connection for all inserts (much faster than open/close per file)
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()

        for idx, p in enumerate(paths, start=1):
            try:
                # Show progress in button text so user knows app is working
                self.after(0, lambda i=idx, t=total: self.multi_upload_btn.configure(
                    text=f"Processing {i}/{t}..."
                ))

                raw_info = extract_raw_info_from_pdf(p)
                text = raw_info.get("text", "")
                candidate_info = extract_candidate_info_from_pdf(p)
                score = calculate_similarity(text, jd_text)
                fmt = ats_format_score(raw_info)

                candidate = {
                    "name": candidate_info["name"] or os.path.splitext(os.path.basename(p))[0],
                    "email": candidate_info["email"],
                    "phone": candidate_info["phone"],
                    "skills": candidate_info["skills"],
                    "experience": candidate_info["experience"],
                    "role": "Applied Role",
                    "score": score,
                    "path": p,
                    "pages": raw_info.get("pages", 0),
                    "images": raw_info.get("images", 0),
                    "format_score": fmt,
                    "uploaded_at": datetime.datetime.now().isoformat()
                }
                processed.append(candidate)

                cur.execute(
                    "INSERT INTO candidates (name, email, phone, role, score, skills, experience, path, uploaded_at) VALUES (?,?,?,?,?,?,?,?,?)",
                    (
                        candidate["name"],
                        candidate["email"],
                        candidate["phone"],
                        candidate["role"],
                        candidate["score"],
                        ", ".join(candidate["skills"]),
                        candidate["experience"],
                        candidate["path"],
                        candidate["uploaded_at"]
                    )
                )
            except Exception:
                # Skip broken PDFs without crashing the whole process
                continue

        conn.commit()
        conn.close()

        processed.sort(key=lambda x: x["score"], reverse=True)
        self.candidates = processed
        self.after(0, self._finish_multi_upload)

    def _finish_multi_upload(self):
        self.spinner.stop()
        self.spinner.pack_forget()
        # Restore button to original state
        self.multi_upload_btn.configure(
            state="normal",
            text="📁 Upload Multiple Resumes (HR)"
        )
        self.update_hr_candidate_display()
        messagebox.showinfo(
            "Upload Complete",
            f"Processed {len(self.candidates)} resumes successfully.\nClick 'Export Selected as CSV' to download results."
        )

    def update_hr_candidate_display(self):
        if not hasattr(self, "hr_listbox"):
            return
        for widget in self.hr_listbox.winfo_children():
            widget.destroy()
        if not self.candidates:
            lbl = ctk.CTkLabel(self.hr_listbox, text="No candidates processed yet.", anchor="w")
            lbl.pack(fill="x", padx=10, pady=6)
            return
        for idx, c in enumerate(self.candidates, start=1):
            frame = ctk.CTkFrame(self.hr_listbox, corner_radius=6)
            frame.pack(fill="x", padx=8, pady=6)
            left = ctk.CTkLabel(frame, text=f"{idx}. {c['name']} — Score: {c['score']}%  Format: {c['format_score']}", anchor="w")
            left.pack(side="left", padx=8, pady=6)
            btn_view = ctk.CTkButton(frame, text="View", width=70, command=lambda p=c['path']: self.open_file_path(p))
            btn_view.pack(side="right", padx=6)
            btn_short = ctk.CTkButton(frame, text="Shortlist", width=90, command=lambda cand=c: self.shortlist_candidate(cand))
            btn_short.pack(side="right", padx=6)

    def open_file_path(self, path):
        try:
            os.startfile(path)
        except Exception:
            try:
                webbrowser.open(path)
            except Exception:
                messagebox.showerror("Open Failed", "Could not open the file.")

    def shortlist_candidate(self, candidate):
        note = simpledialog.askstring("Shortlist Note", f"Add an internal note for {candidate['name']} (optional):")
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT id FROM candidates WHERE path=? ORDER BY id DESC LIMIT 1", (candidate["path"],))
        row = c.fetchone()
        if row:
            cid = row[0]
            c.execute("INSERT OR REPLACE INTO shortlist (id, note, shortlisted_at) VALUES (?,?,?)",
                      (cid, note or "", datetime.datetime.now().isoformat()))
            conn.commit()
            messagebox.showinfo("Shortlisted", f"{candidate['name']} has been shortlisted.")
        else:
            messagebox.showwarning("Not Found", "Candidate record not found in database.")
        conn.close()

    # =====================================================================
    # FIX 2: export_shortlist_csv
    # Exports exactly 7 columns matching the image:
    # Candidate Name | Email | Phone | Skills | Experience (Years) | Score | Rank
    # Rank = Selected / Shortlisted / Rejected based on score thresholds
    # Uses in-memory self.candidates list — no DB dependency
    # =====================================================================
    def export_shortlist_csv(self):
        # Use in-memory candidates list (always up to date after upload)
        if not self.candidates:
            messagebox.showinfo(
                "No Candidates",
                "No candidates to export.\nPlease switch to HR Mode, upload resumes, then export."
            )
            return

        def get_rank(score):
            """Assign rank label based on ATS score."""
            try:
                s = float(score)
            except (ValueError, TypeError):
                s = 0
            if s >= 80:
                return "Selected"
            elif s >= 60:
                return "Shortlisted"
            else:
                return "Rejected"

        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")],
            initialfile="Selected_Candidates.csv"
        )
        if not path:
            return

        try:
            with open(path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                # Exact 7 headers matching the image
                writer.writerow([
                    "Candidate Name",
                    "Email",
                    "Phone",
                    "Skills",
                    "Experience (Years)",
                    "Score",
                    "Rank"
                ])
                for c in self.candidates:
                    name       = c.get("name", "") or ""
                    email      = c.get("email", "") or ""
                    phone      = c.get("phone", "") or ""
                    skills     = c.get("skills", [])
                    experience = c.get("experience", "") 
                    score      = c.get("score", 0)
                    rank       = get_rank(score)

                    # skills is a list — join to string
                    if isinstance(skills, list):
                        skills = ", ".join(skills)

                    writer.writerow([
                        name,
                        email,
                        phone,
                        skills,
                        experience if experience else "",
                        round(float(score), 2) if score else 0,
                        rank
                    ])

            messagebox.showinfo("Export Successful", f"CSV saved successfully to:\n{path}")

        except PermissionError:
            messagebox.showerror("Permission Denied", f"Cannot save to:\n{path}\nPlease choose a different location.")
        except Exception as e:
            messagebox.showerror("Export Failed", f"An error occurred while saving:\n{str(e)}")
    # =====================================================================
    # END FIX 2
    # =====================================================================

    def open_shortlist_manager(self):
        w = ctk.CTkToplevel(self)
        w.title("Shortlist Manager")
        w.geometry("800x600")

        frame_top = ctk.CTkFrame(w)
        frame_top.pack(fill="both", expand=True, padx=12, pady=12)

        left = ctk.CTkFrame(frame_top)
        left.pack(side="left", fill="both", expand=True, padx=(0,6))
        right = ctk.CTkFrame(frame_top)
        right.pack(side="right", fill="both", expand=True, padx=(6,0))

        list_frame = ctk.CTkScrollableFrame(left)
        list_frame.pack(fill="both", expand=True, padx=6, pady=6)
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT id,name,score,skills,path,uploaded_at FROM candidates ORDER BY score DESC")
        all_cands = c.fetchall()
        conn.close()
        for row in all_cands:
            cid, name, score, skills, path, uploaded_at = row
            f = ctk.CTkFrame(list_frame)
            f.pack(fill="x", padx=6, pady=6)
            lbl = ctk.CTkLabel(f, text=f"{name} — {score}% — {skills[:80]}")
            lbl.pack(side="left", padx=6)
            btn_short = ctk.CTkButton(f, text="Shortlist", width=90,
                                      command=lambda id=cid: self._shortlist_by_id(id, w))
            btn_short.pack(side="right", padx=6)
            btn_view = ctk.CTkButton(f, text="Open", width=70, command=lambda p=path: self.open_file_path(p))
            btn_view.pack(side="right", padx=6)

        s_frame = ctk.CTkScrollableFrame(right)
        s_frame.pack(fill="both", expand=True, padx=6, pady=6)
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT s.id, candidates.name, candidates.score, s.note, s.shortlisted_at, candidates.path FROM shortlist s JOIN candidates ON s.id = candidates.id")
        shortlisted = c.fetchall()
        conn.close()
        if not shortlisted:
            lbl = ctk.CTkLabel(s_frame, text="No shortlisted candidates.")
            lbl.pack(padx=6, pady=6)
        else:
            for row in shortlisted:
                cid, name, score, note, when, path = row
                f = ctk.CTkFrame(s_frame)
                f.pack(fill="x", padx=6, pady=6)
                lbl = ctk.CTkLabel(f, text=f"{name} — {score}% — {when}\nNote: {note or '-'}", anchor="w", justify="left")
                lbl.pack(side="left", padx=6)
                btn_view = ctk.CTkButton(f, text="Open", width=70, command=lambda p=path: self.open_file_path(p))
                btn_view.pack(side="right", padx=6)
                btn_remove = ctk.CTkButton(f, text="Remove", width=90, command=lambda id=cid: self._remove_from_shortlist(id, w))
                btn_remove.pack(side="right", padx=6)

    def _shortlist_by_id(self, cid, parent_window=None):
        note = simpledialog.askstring("Shortlist Note", f"Add an internal note for candidate id {cid} (optional):")
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("INSERT OR REPLACE INTO shortlist (id, note, shortlisted_at) VALUES (?,?,?)",
                  (cid, note or "", datetime.datetime.now().isoformat()))
        conn.commit()
        conn.close()
        messagebox.showinfo("Shortlisted", f"Candidate id {cid} shortlisted.")
        if parent_window:
            parent_window.destroy()
            self.open_shortlist_manager()

    def _remove_from_shortlist(self, cid, parent_window=None):
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("DELETE FROM shortlist WHERE id=?", (cid,))
        conn.commit()
        conn.close()
        messagebox.showinfo("Removed", f"Candidate id {cid} removed from shortlist.")
        if parent_window:
            parent_window.destroy()
            self.open_shortlist_manager()

    # --- Ranking flow for single resume (Fresher mode) ---
    def start_ranking(self):
        if not self.resume_path:
            self.output_label.configure(text="❌ Please upload a resume first.")
            return

        if not self.resume_text.strip():
            try:
                self.resume_text = extract_text_from_pdf(self.resume_path)
            except Exception:
                self.resume_text = ""

        self.jd_text = self.jd_input.get("1.0", "end").lower().strip()
        if not self.jd_text or self.jd_text == "paste job description here...":
            self.output_label.configure(text="❌ Please enter the job description.")
            return

        self.check_score_btn.configure(state="disabled")
        self.spinner.pack(pady=10, padx=20, fill="x")
        self.spinner.start()

        self.score_progress.set(0)
        self.score_label.configure(text="")
        self.output_label.configure(text="")

        threading.Thread(target=self.rank_resume, daemon=True).start()

    def rank_resume(self):
        try:
            score = calculate_similarity(self.resume_text, self.jd_text)
            missing = find_missing_keywords(self.resume_text, self.jd_text)
            skills = extract_skills(self.resume_text)
            info = extract_raw_info_from_pdf(self.resume_path) if self.resume_path else {"text": self.resume_text, "pages":0, "images":0}
            fmt_score = ats_format_score(info)
            error = None
        except Exception as e:
            score, missing, skills, fmt_score, error = 0, [], [], 0, f"❌ Error: {e}"
        self.after(0, self.rank_finished, score, missing, skills, fmt_score, error)

    def rank_finished(self, score, missing, skills, fmt_score, error):
        self.spinner.stop()
        self.spinner.pack_forget()
        self.check_score_btn.configure(state="normal")

        if error:
            self.output_label.configure(text=error)
            return

        try:
            if not self.right_panel.winfo_ismapped():
                self.right_panel.pack(side="right", fill="both", expand=True, pady=10)
        except Exception:
            pass

        try:
            if not self.score_label.winfo_ismapped():
                self.score_label.pack(pady=(20, 10))
        except Exception:
            pass

        try:
            if not self.score_progress.winfo_ismapped():
                self.score_progress.pack(pady=(0, 15))
        except Exception:
            pass

        try:
            if not self.output_label.winfo_ismapped():
                self.output_label.pack(pady=(0, 10), padx=20)
        except Exception:
            pass

        display_text = f"Format Score: {fmt_score}%\n\n"
        display_text += f"Missing Keywords ({min(30,len(missing))}): " + ", ".join(missing[:30])
        self.output_label.configure(text=display_text)

        self.animate_progress_bar(score)
        self.animate_score_label(score)

        skills_text = "Skills found: " + (", ".join(skills) if skills else "None detected")
        self.output_label.configure(text=self.output_label.cget("text") + "\n\n" + skills_text)

        if score < 50:
            try:
                url = "https://img.youtube.com/vi/6HPs3i2Nth0/0.jpg"
                with urllib.request.urlopen(url) as u:
                    data = u.read()
                img = Image.open(io.BytesIO(data)).resize((320, 180))
                thumb = ImageTk.PhotoImage(img)

                if self.video_thumbnail_label:
                    self.video_thumbnail_label.destroy()
                self.video_thumbnail_label = ctk.CTkLabel(self.right_panel, image=thumb, text="")
                self.video_thumbnail_label.image = thumb
                self.video_thumbnail_label.pack(pady=8)

                if self.video_button:
                    self.video_button.destroy()
                self.video_button = ctk.CTkButton(self.right_panel, text="📺 Watch Video Advice", command=self.open_video)
                self.video_button.pack()
            except Exception:
                pass

    def animate_progress_bar(self, target_score):
        self.score_progress.set(0)
        current = 0
        step = 1

        def step_fill():
            nonlocal current
            if current < target_score:
                current += step
                if current > target_score:
                    current = target_score
                self.score_progress.set(current / 100)
                self.after(10, step_fill)

        step_fill()

    def animate_score_label(self, score):
        if score >= 75:
            base = (46, 204, 113)
        elif score >= 50:
            base = (243, 156, 18)
        else:
            base = (231, 76, 60)

        steps, delay = 10, 50
        self.score_label.configure(text=f"ATS Score: {score}%")

        def fade(step=0):
            if step > steps:
                return
            ratio = step / steps
            r = int(base[0]*ratio + 255*(1-ratio))
            g = int(base[1]*ratio + 255*(1-ratio))
            b = int(base[2]*ratio + 255*(1-ratio))
            try:
                self.score_label.configure(text_color=f"#{r:02x}{g:02x}{b:02x}")
            except Exception:
                pass
            self.after(delay, lambda: fade(step+1))

        fade()

    def open_video(self):
        webbrowser.open("https://youtu.be/6HPs3i2Nth0?si=BqIPvCZdtDkstlUh")

    # --- Format check action ---
    def run_format_check(self):
        if not self.resume_path:
            messagebox.showerror("No Resume", "Please upload a resume first to run format check.")
            return
        info = extract_raw_info_from_pdf(self.resume_path)
        fmt = ats_format_score(info)
        msg = f"Format Score: {fmt}%\nPages: {info.get('pages')}\nImages found: {info.get('images')}\n\n"
        if fmt < 60:
            msg += "Suggestions:\n- Make resume shorter (1-2 pages) if possible.\n- Avoid embedding images or complex tables.\n- Use plain text headings and bullet lists.\n"
        else:
            msg += "Formatting looks reasonable for ATS.\n"
        messagebox.showinfo("Format Check Result", msg)

    # --- Learning roadmap action (FIXED) ---
    def generate_roadmap_action(self):
        if not self.resume_text.strip():
            messagebox.showerror("No Resume", "Please upload a resume first to generate a roadmap.")
            return
        jd_text = self.jd_input.get("1.0", "end").lower().strip()
        if not jd_text or jd_text == "paste job description here...":
            messagebox.showerror("No JD", "Please paste the job description first.")
            return

        jd_skills = [skill for skill in SKILLS_DB if skill in jd_text]
        resume_skills = extract_skills(self.resume_text)
        missing_skills = [s for s in jd_skills if s not in resume_skills]

        if not missing_skills:
            keywords_missing = find_missing_keywords(self.resume_text, jd_text)
            fallback = []
            for k in keywords_missing:
                for sk in SKILLS_DB:
                    if sk in k or k in sk:
                        fallback.append(sk)
            missing_skills = list(dict.fromkeys(fallback))

        if not missing_skills:
            keywords_missing = find_missing_keywords(self.resume_text, jd_text)
            missing_skills = keywords_missing[:6]

        roadmap = generate_learning_roadmap(missing_skills, days=30)

        w = ctk.CTkToplevel(self)
        w.title("Learning Roadmap (30 days)")
        w.geometry("700x520")
        t = ctk.CTkTextbox(w, wrap="word", height=420, width=660)
        t.pack(fill="both", expand=True, padx=10, pady=10)
        t.insert("0.0", roadmap)
        t.configure(state="disabled")

    # --- Interview question generator action ---
    def generate_questions_action(self):
        if not self.resume_text.strip():
            messagebox.showerror("No Resume", "Please upload a resume first to generate questions.")
            return
        skills = extract_skills(self.resume_text)
        if not skills:
            jd_text = self.jd_input.get("1.0", "end").lower().strip()
            skills = [w for w in extract_keywords(jd_text) if any(skill in w for skill in SKILLS_DB)]
        questions = generate_interview_questions(skills, top_n=6)
        w = ctk.CTkToplevel(self)
        w.title("Interview Questions")
        w.geometry("700x520")
        t = ctk.CTkTextbox(w, wrap="word", height=420, width=660)
        t.pack(fill="both", expand=True, padx=10, pady=10)
        t.insert("0.0", "\n\n".join(questions))
        t.configure(state="disabled")

if __name__ == "__main__":
   ATSApp().mainloop()
