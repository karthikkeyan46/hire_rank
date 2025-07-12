import customtkinter as ctk
import fitz
from tkinter import filedialog
from sklearn.feature_extraction.text import CountVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import re
import webbrowser
from PIL import Image, ImageTk
import urllib.request
import io
import threading

# ChatGPT popup window class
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
        self.chat_display.insert("end", f"{sender}: {message}\n")
        self.chat_display.configure(state="disabled")
        self.chat_display.see("end")

    def fake_response(self, message):
        import time
        time.sleep(1.5)
        response = self.generate_fake_response(message)
        self.display_message("ChatGPT", response)

    def generate_fake_response(self, message):
        return (
            f"I'm a simulated ChatGPT assistant.\n"
            f"You asked: \"{message}\"\n"
            f"Here’s a helpful suggestion: Ensure your resume contains key job-specific skills, "
            f"quantified achievements, and aligns well with the job description."
        )


def extract_text_from_pdf(file_path):
    return "".join(page.get_text() for page in fitz.open(file_path)).lower()

def calculate_similarity(resume_text, jd_text):
    vectorizer = CountVectorizer().fit_transform([resume_text, jd_text])
    similarity = cosine_similarity(vectorizer[0:1], vectorizer[1:2])
    return round(similarity[0][0] * 100, 2)

def extract_keywords(text):
    return set(re.findall(r'\b[a-zA-Z]{4,}\b', text.lower()))

def find_missing_keywords(resume_text, jd_text):
    return sorted(extract_keywords(jd_text) - extract_keywords(resume_text))

class ATSApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("ATS Resume Ranker")
        self.geometry("1100x700")
        self.minsize(900, 600)
        self.configure(padx=20, pady=20)
        self.resume_text = ""
        self.jd_text = ""

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")

        self.top_frame = ctk.CTkFrame(self, height=50, fg_color="transparent")
        self.top_frame.pack(fill="x", side="top", pady=(0, 15))

        self.title_label = ctk.CTkLabel(self.top_frame, text="ATS Resume Ranker", font=ctk.CTkFont(size=20, weight="bold"))
        self.title_label.pack(side="left")

        self.theme_var = ctk.StringVar(value="dark")
        self.theme_switch = ctk.CTkSwitch(self.top_frame, text="", width=50, height=25, fg_color="#444", progress_color="#0a84ff",
                                          variable=self.theme_var, onvalue="light", offvalue="dark", command=self.toggle_theme)
        self.theme_switch.pack(side="right", padx=10)
        self.theme_label = ctk.CTkLabel(self.top_frame, text="Light", font=ctk.CTkFont(size=12))
        self.theme_label.pack(side="right")
        self.theme_var.trace_add("write", self.update_theme_label)

        self.content_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.content_frame.pack(fill="both", expand=True)

        self.left_panel = ctk.CTkFrame(self.content_frame, width=500, corner_radius=12)
        self.left_panel.pack(side="left", fill="both", expand=False, padx=(0, 15), pady=10)

        self.right_panel = ctk.CTkFrame(self.content_frame, width=500, corner_radius=12)
        self.right_panel.pack(side="right", fill="both", expand=True, pady=10)

        self.upload_btn = ctk.CTkButton(self.left_panel, text="\U0001F4C4 Upload Resume (PDF)", command=self.upload_resume,
                                       corner_radius=10, height=40, font=ctk.CTkFont(size=14, weight="bold"))
        self.upload_btn.pack(pady=(20, 10), padx=20, fill="x")

        self.jd_label = ctk.CTkLabel(self.left_panel, text="Paste Job Description Below:", font=ctk.CTkFont(size=14))
        self.jd_label.pack(anchor="w", padx=20, pady=(10, 5))

        self.jd_input = ctk.CTkTextbox(self.left_panel, height=200, width=460, corner_radius=8,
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

        self.check_score_btn = ctk.CTkButton(self.left_panel, text="Check ATS Score", command=self.start_ranking,
                                             corner_radius=10, height=40, font=ctk.CTkFont(size=14, weight="bold"))
        self.check_score_btn.pack(padx=20, pady=10, fill="x")

        self.spinner = ctk.CTkProgressBar(self.left_panel, mode="indeterminate", corner_radius=10)

        self.score_label = ctk.CTkLabel(self.right_panel, text="", font=ctk.CTkFont(size=28, weight="bold"))
        self.score_label.pack(pady=(40, 10))

        self.score_progress = ctk.CTkProgressBar(self.right_panel, width=400, height=25, corner_radius=10)
        self.score_progress.set(0)
        self.score_progress.pack(pady=(0, 25))

        self.output_label = ctk.CTkLabel(self.right_panel, text="", wraplength=450, justify="left",
                                        font=ctk.CTkFont(size=14))
        self.output_label.pack(pady=(0, 20), padx=20)

        self.video_thumbnail_label = None
        self.video_button = None
        self.chat_popup = None

        self.chat_button = ctk.CTkButton(self, text="\U0001F4AC", width=50, height=50, corner_radius=25,
                                         fg_color="#0a84ff", hover_color="#006fd6",
                                         font=ctk.CTkFont(size=22), command=self.show_chat_popup)
        self.chat_button.place(relx=1.0, rely=1.0, x=-20, y=-20, anchor="se")

    def show_chat_popup(self):
        if self.chat_popup and self.chat_popup.winfo_exists():
            self.chat_popup.focus()
        else:
            self.chat_popup = ChatGPTPopup(self)
            self.chat_popup.grab_set()

    def update_theme_label(self, *args):
        self.theme_label.configure(text="Light" if self.theme_var.get() == "light" else "Dark")

    def toggle_theme(self):
        ctk.set_appearance_mode(self.theme_var.get())

    def upload_resume(self):
        path = filedialog.askopenfilename(filetypes=[("PDF files", "*.pdf")])
        if path:
            self.resume_text = extract_text_from_pdf(path)
            self.output_label.configure(text="\u2705 Resume uploaded successfully.")
            self.score_label.configure(text="")
            self.score_progress.set(0)
            if self.video_thumbnail_label:
                self.video_thumbnail_label.destroy()
                self.video_thumbnail_label = None
            if self.video_button:
                self.video_button.destroy()
                self.video_button = None

    def start_ranking(self):
        if not self.resume_text.strip():
            self.output_label.configure(text="\u274C Please upload a resume first.")
            return
        self.jd_text = self.jd_input.get("1.0", "end").lower().strip()
        if not self.jd_text or self.jd_text == "paste job description here...":
            self.output_label.configure(text="\u274C Please enter the job description.")
            return

        self.check_score_btn.configure(state="disabled")
        self.spinner.pack(pady=10, padx=20, fill="x")
        self.spinner.start()

        self.score_progress.set(0)
        self.score_label.configure(text="")
        self.output_label.configure(text="")

        threading.Thread(target=self.rank_resume).start()

    def rank_resume(self):
        try:
            score = calculate_similarity(self.resume_text, self.jd_text)
            missing = find_missing_keywords(self.resume_text, self.jd_text)
            error = None
        except Exception as e:
            score, missing, error = 0, [], f"\u274C Error during ranking: {e}"
        self.after(0, self.rank_finished, score, missing, error)

    def rank_finished(self, score, missing, error):
        self.spinner.stop()
        self.spinner.pack_forget()
        self.check_score_btn.configure(state="normal")

        if error:
            self.output_label.configure(text=error)
            return

        self.animate_progress_bar(score)
        self.animate_score_label(score)

        missing_text = ", ".join(missing[:30])
        if len(missing) > 30:
            missing_text += f"\n...and {len(missing) - 30} more."
        self.output_label.configure(text=f"\u274C Missing Keywords:\n{missing_text}")

        if self.video_thumbnail_label:
            self.video_thumbnail_label.destroy()
            self.video_thumbnail_label = None
        if self.video_button:
            self.video_button.destroy()
            self.video_button = None

        if score < 50:
            try:
                url = "https://img.youtube.com/vi/6HPs3i2Nth0/0.jpg"
                with urllib.request.urlopen(url) as u:
                    data = u.read()
                img = Image.open(io.BytesIO(data)).resize((320, 180))
                thumb = ImageTk.PhotoImage(img)

                self.video_thumbnail_label = ctk.CTkLabel(self.right_panel, image=thumb, text="")
                self.video_thumbnail_label.image = thumb
                self.video_thumbnail_label.pack(pady=10)

                self.video_button = ctk.CTkButton(self.right_panel, text="\U0001F4FA Watch Video Advice", command=self.open_video)
                self.video_button.pack()
            except Exception as e:
                self.output_label.configure(text=self.output_label.cget("text") + f"\n\n\u26A0\uFE0F Error loading video: {e}")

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
            self.score_label.configure(text_color=f"#{r:02x}{g:02x}{b:02x}")
            self.after(delay, lambda: fade(step+1))

        fade()

    def open_video(self):
        webbrowser.open("https://youtu.be/6HPs3i2Nth0?si=BqIPvCZdtDkstlUh")

if __name__ == "__main__":
    ATSApp().mainloop()
