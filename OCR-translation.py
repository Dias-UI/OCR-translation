import os
import base64
import json
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk
from tkinterdnd2 import DND_FILES, TkinterDnD

import customtkinter as ctk
import requests
import fitz  # PyMuPDF for PDF handling
from PIL import Image
import io

# --- Main Application Class ---

class KhmerOCRApp(TkinterDnD.Tk):
    """
    A desktop application to transcribe and translate text from images
    containing both Khmer and English, using the OpenRouter API.
    """

    def __init__(self):
        super().__init__()
        # Apply customtkinter styling to the TkinterDnD window
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        # --- Core App Setup ---
        self.title("Khmer/English OCR & Translation")
        self.geometry("1200x800")  # Increased size for new widgets
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        # --- API & Data Configuration ---
        self.openrouter_url = "https://openrouter.ai/api/v1/chat/completions"
        # Get API key from environment variable, fallback to empty string
        self.api_key = os.environ.get("OPENROUTER_KEY", "")
        self.api_key_var = tk.StringVar(value=self.api_key)
        self.image_files = []

        # Vision-capable models from OpenRouter with pricing
        # Format: "model_id": {"name": "Display Name", "input": price, "output": price, "speed": "rating", "quality": "rating"}
        self.models = {
            # BUDGET TIER - Best Value ($0.06-$0.15 input)
            "google/gemma-4-26b-a4b-it": {"name": "Gemma-4 26B-A4B", "input": 0.06, "output": 0.33, "speed": "Very Fast", "quality": "Excellent"},
            "qwen/qwen3.5-flash-02-23": {"name": "Qwen 3.5 Flash", "input": 0.065, "output": 0.26, "speed": "Very Fast", "quality": "Very Good"},
            "google/gemma-4-31b-it": {"name": "Gemma-4 31B", "input": 0.13, "output": 0.38, "speed": "Very Fast", "quality": "Excellent"},
            "openai/gpt-5.4-nano": {"name": "GPT-5.4 Nano", "input": 0.2, "output": 1.25, "speed": "Fast", "quality": "Very Good"},
            
            # MID-TIER - Good Balance ($0.25-$0.5 input)
            "qwen/qwen3.6-flash": {"name": "Qwen 3.6 Flash", "input": 0.25, "output": 1.5, "speed": "Very Fast", "quality": "Very Good"},
            "google/gemini-3.1-flash-lite-preview": {"name": "Gemini 3.1 Flash Lite Preview", "input": 0.25, "output": 1.5, "speed": "Very Fast", "quality": "Very Good"},
            "google/gemini-flash-latest": {"name": "Gemini Flash Latest", "input": 0.5, "output": 3, "speed": "Very Fast", "quality": "Excellent"},
            
            # PREMIUM TIER - Top Quality
            "x-ai/grok-4.20": {"name": "Grok 4.20", "input": 1.25, "output": 2.5, "speed": "Fast", "quality": "Excellent"},
        }
        self.selected_model = tk.StringVar(value="google/gemma-4-31b-it")  # Default to Gemma 4 31B
        self.translate_var = tk.BooleanVar(value=True)
        self.current_result_index = 0
        self.results = []  # Stores tuples of (original, translated, cost)
        self.total_cost = 0.0

        # --- UI Construction ---
        self._setup_ui()

    def _setup_ui(self):
        """Creates and arranges all the UI components."""
        main_container = ctk.CTkFrame(self)
        main_container.pack(fill="both", expand=True, padx=10, pady=10)
        
        # Enable drag and drop on the main window
        self.drop_target_register(DND_FILES)
        self.dnd_bind('<<Drop>>', self._on_drop)

        main_container.grid_columnconfigure(0, weight=1)
        main_container.grid_rowconfigure(3, weight=1) # Results row

        # 1. Title
        title_label = ctk.CTkLabel(main_container, text="Khmer/English OCR & Translation", font=ctk.CTkFont(size=24, weight="bold"))
        title_label.grid(row=0, column=0, columnspan=2, pady=(5, 15), sticky="w")

        # 2. API & Model Settings Frame (single row)
        settings_frame = ctk.CTkFrame(main_container)
        settings_frame.grid(row=1, column=0, columnspan=2, pady=10, sticky="ew")
        settings_frame.grid_columnconfigure(1, weight=0)
        settings_frame.grid_columnconfigure(3, weight=1)

        api_label = ctk.CTkLabel(settings_frame, text="API Key:", font=ctk.CTkFont(size=12))
        api_label.grid(row=0, column=0, padx=(10, 5), pady=10)
        api_entry = ctk.CTkEntry(settings_frame, textvariable=self.api_key_var, show="*", width=200, font=ctk.CTkFont(size=12))
        api_entry.grid(row=0, column=1, padx=5, pady=10, sticky="w")
        
        test_button = ctk.CTkButton(settings_frame, text="Test", width=80, command=self._start_test_thread, font=ctk.CTkFont(size=12))
        test_button.grid(row=0, column=2, padx=10, pady=10)

        model_label = ctk.CTkLabel(settings_frame, text="Model:", font=ctk.CTkFont(size=12))
        model_label.grid(row=0, column=3, padx=(20, 5), pady=10, sticky="e")
        
        # Create model display list with pricing
        model_displays = []
        model_to_id = {}
        for model_id, info in self.models.items():
            quality_label = {"Basic": "[Budget]", "Good": "[Good]", "Very Good": "[Better]", "Excellent": "[Best]"}
            label = quality_label.get(info['quality'], "")
            display_text = f"{info['name']} - ${info['input']:.2f}in/${info['output']:.2f}out - {info['speed']} {label}"
            model_displays.append(display_text)
            model_to_id[display_text] = model_id
        
        self.model_to_id = model_to_id
        model_menu = ctk.CTkComboBox(settings_frame, values=model_displays,
                                     command=self._on_model_select, width=450, font=ctk.CTkFont(size=12))
        model_menu.set(model_displays[0])
        model_menu.grid(row=0, column=4, padx=5, pady=10, sticky="w")

        # 3. Controls Frame
        controls_frame = ctk.CTkFrame(main_container)
        controls_frame.grid(row=2, column=0, columnspan=2, pady=10, sticky="ew")

        self.select_button = ctk.CTkButton(controls_frame, text="Select Images", command=self._select_images, font=ctk.CTkFont(size=12))
        self.select_button.pack(side="left", padx=10, pady=10)

        self.process_button = ctk.CTkButton(controls_frame, text="Process Images", command=self._start_processing_thread, state="disabled", font=ctk.CTkFont(size=12))
        self.process_button.pack(side="left", padx=10, pady=10)
        
        self.translate_checkbox = ctk.CTkCheckBox(controls_frame, text="Translate Text", variable=self.translate_var, onvalue=True, offvalue=False, font=ctk.CTkFont(size=12))
        self.translate_checkbox.pack(side="left", padx=20, pady=10)

        self.file_status_label = ctk.CTkLabel(controls_frame, text="No files selected.", font=ctk.CTkFont(size=12))
        self.file_status_label.pack(side="right", padx=10, pady=10)

        # 4. Results Frame with two columns (Original and Translated)
        results_frame = ctk.CTkFrame(main_container)
        results_frame.grid(row=3, column=0, columnspan=2, sticky="nsew", pady=10)
        results_frame.grid_rowconfigure(1, weight=1)
        results_frame.grid_columnconfigure(0, weight=1)
        results_frame.grid_columnconfigure(1, weight=1)

        # Original Text Column
        original_label = ctk.CTkLabel(results_frame, text="Original Text (Transcription)", font=ctk.CTkFont(size=10, weight="bold"), height=20)
        original_label.grid(row=0, column=0, sticky="ew", padx=(0, 5), pady=0)

        original_text_frame = ctk.CTkFrame(results_frame)
        original_text_frame.grid(row=1, column=0, sticky="nsew", padx=(0, 5), pady=(2, 0))
        original_text_frame.grid_rowconfigure(0, weight=1)
        original_text_frame.grid_columnconfigure(0, weight=1)

        self.original_text = ctk.CTkTextbox(original_text_frame, wrap="word", font=ctk.CTkFont(size=13))
        self.original_text.grid(row=0, column=0, sticky="nsew")
        self.original_text.configure(state="disabled")

        self.copy_original_button = ctk.CTkButton(results_frame, text="Copy Original", state="disabled", command=lambda: self._copy_from_textbox("original"), font=ctk.CTkFont(size=12))
        self.copy_original_button.grid(row=2, column=0, sticky="ew", padx=(0, 5), pady=(5, 0))

        # Translated Text Column
        translated_label = ctk.CTkLabel(results_frame, text="Translated English", font=ctk.CTkFont(size=10, weight="bold"), height=20)
        translated_label.grid(row=0, column=1, sticky="ew", padx=(5, 0), pady=0)

        translated_text_frame = ctk.CTkFrame(results_frame)
        translated_text_frame.grid(row=1, column=1, sticky="nsew", padx=(5, 0), pady=(2, 0))
        translated_text_frame.grid_rowconfigure(0, weight=1)
        translated_text_frame.grid_columnconfigure(0, weight=1)

        self.translated_text = ctk.CTkTextbox(translated_text_frame, wrap="word", font=ctk.CTkFont(size=13))
        self.translated_text.grid(row=0, column=0, sticky="nsew")
        self.translated_text.configure(state="disabled")

        self.copy_translated_button = ctk.CTkButton(results_frame, text="Copy Translated", state="disabled", command=lambda: self._copy_from_textbox("translated"), font=ctk.CTkFont(size=12))
        self.copy_translated_button.grid(row=2, column=1, sticky="ew", padx=(5, 0), pady=(5, 0))

        # 5. Navigation Bar (for multiple images) - Simplified with centered arrows and counter
        nav_frame = ctk.CTkFrame(main_container)
        nav_frame.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(10, 5))
        
        # Center the navigation controls
        nav_inner_frame = ctk.CTkFrame(nav_frame, fg_color="transparent")
        nav_inner_frame.pack(expand=True)

        self.left_arrow_button = ctk.CTkButton(nav_inner_frame, text="◄", width=50, font=ctk.CTkFont(size=16),
                                               command=self._navigate_previous, state="disabled")
        self.left_arrow_button.pack(side="left", padx=5)

        self.nav_label = ctk.CTkLabel(nav_inner_frame, text="", font=ctk.CTkFont(size=13))
        self.nav_label.pack(side="left", padx=15)

        self.right_arrow_button = ctk.CTkButton(nav_inner_frame, text="►", width=50, font=ctk.CTkFont(size=16),
                                                command=self._navigate_next, state="disabled")
        self.right_arrow_button.pack(side="left", padx=5)

        # 6. Status Bar
        self.status_bar = ctk.CTkLabel(main_container, text="Ready. Enter API Key and select images to begin.", anchor="w", font=ctk.CTkFont(size=12))
        self.status_bar.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(5, 0))


    # --- UI Callbacks & Event Handlers ---

    def _on_model_select(self, display_name: str):
        """Handles model selection from the dropdown."""
        model_id = self.model_to_id.get(display_name, "google/gemini-2.5-flash-lite")
        self.selected_model.set(model_id)
        self.update_status(f"Model set to {self.models[model_id]['name']}.")
        
    def _select_images(self):
        """Opens a file dialog to select image files or PDFs."""
        filetypes = [
            ("All Supported Files", "*.jpg *.jpeg *.png *.bmp *.webp *.pdf"),
            ("Image Files", "*.jpg *.jpeg *.png *.bmp *.webp"),
            ("PDF Files", "*.pdf"),
            ("All Files", "*.*")
        ]
        files = filedialog.askopenfilenames(title="Select Images or PDFs", filetypes=filetypes)
        if files:
            self._process_selected_files(list(files))
    
    def _on_drop(self, event):
        """Handle drag and drop of files onto the window."""
        files = self.tk.splitlist(event.data)
        self._process_selected_files(files)
    
    def _process_selected_files(self, files):
        """Process selected files, converting PDFs to images if needed."""
        self.image_files = []
        self.pdf_page_count = 0
        
        for file_path in files:
            file_path = file_path.strip('{}')  # Remove curly braces from Windows paths
            if file_path.lower().endswith('.pdf'):
                # Convert PDF pages to images
                pdf_images = self._convert_pdf_to_images(file_path)
                self.image_files.extend(pdf_images)
                self.pdf_page_count += len(pdf_images)
            else:
                self.image_files.append(file_path)
        
        count = len(self.image_files)
        
        # Calculate estimated cost
        model_id = self.selected_model.get()
        model_info = self.models[model_id]
        # Rough estimate: 500 tokens input, 1000 tokens output per image
        estimated_cost_per_image = (model_info['input'] * 500 + model_info['output'] * 1000) / 1_000_000
        total_estimated_cost = estimated_cost_per_image * count
        
        pdf_info = f" ({self.pdf_page_count} pages from PDFs)" if self.pdf_page_count > 0 else ""
        status_text = f"{count} image(s) selected{pdf_info} • Est. cost: ${total_estimated_cost:.4f}"
        self.file_status_label.configure(text=status_text)
        self.process_button.configure(state="normal")
        self.update_status(f"Ready to process {count} image(s).")
        
        # Reset navigation
        self.current_result_index = 0
        self.results = []
    
    def _convert_pdf_to_images(self, pdf_path: str) -> list[str]:
        """Convert PDF pages to images and save them temporarily."""
        temp_images = []
        try:
            doc = fitz.open(pdf_path)
            for page_num in range(len(doc)):
                page = doc[page_num]
                # Render page to image with higher zoom for better table detection
                # Using 3x zoom instead of 2x to capture table details better
                pix = page.get_pixmap(matrix=fitz.Matrix(3, 3), alpha=False)
                img_data = pix.tobytes("png")
                
                # Save to temporary file
                temp_dir = Path("image files")
                temp_dir.mkdir(exist_ok=True)
                temp_filename = temp_dir / f"{Path(pdf_path).stem}_page_{page_num + 1}.png"
                
                with open(temp_filename, "wb") as f:
                    f.write(img_data)
                
                temp_images.append(str(temp_filename))
            
            doc.close()
            self.update_status(f"Converted {len(temp_images)} pages from PDF: {Path(pdf_path).name}")
        except Exception as e:
            self.update_status(f"Error converting PDF {Path(pdf_path).name}: {e}")
        
        return temp_images

    def _start_processing_thread(self):
        """Initiates the image processing in a separate thread to keep the UI responsive."""
        if not self.image_files:
            self.update_status("No images selected to process.")
            return

        self.process_button.configure(state="disabled")
        self.select_button.configure(state="disabled")
        # Clear textboxes
        self.original_text.configure(state="normal")
        self.original_text.delete("1.0", "end")
        self.original_text.configure(state="disabled")
        self.translated_text.configure(state="normal")
        self.translated_text.delete("1.0", "end")
        self.translated_text.configure(state="disabled")
        self.copy_original_button.configure(state="disabled")
        self.copy_translated_button.configure(state="disabled")
        
        thread = threading.Thread(target=self._process_images_task)
        thread.daemon = True
        thread.start()

    def _start_test_thread(self):
        """Starts a thread to test the API connection."""
        self.update_status("Testing connection...")
        thread = threading.Thread(target=self._test_connection)
        thread.daemon = True
        thread.start()

    # --- Backend & API Logic ---
    
    def _test_connection(self):
        """Tests the API key and connection to OpenRouter."""
        api_key = self.api_key_var.get()
        if not api_key or "sk-or-v1" not in api_key:
            self.update_status("Error: Please enter a valid OpenRouter API key.")
            return
            
        self.update_status("Testing connection to OpenRouter...")
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        
        try:
            # Simple test request
            test_payload = {
                "model": self.selected_model.get(),
                "messages": [{"role": "user", "content": "Hi"}],
                "max_tokens": 10
            }
            
            response = requests.post(self.openrouter_url, headers=headers, 
                                   json=test_payload, timeout=10)
            
            if response.status_code == 200:
                self.update_status(f"✓ Connected! Using model: {self.models[self.selected_model.get()]['name']}")
                return True
            else:
                self.update_status(f"✗ Connection failed: {response.status_code} - {response.reason}")
                return False
                
        except Exception as e:
            self.update_status(f"✗ Connection error: {str(e)}")
            return False


    def _process_images_task(self):
        """The core worker function that processes each image."""
        api_key = self.api_key_var.get()
        if not api_key or "sk-or-v1" not in api_key:
            self.update_status("Error: API key is not set or invalid.")
            self._finalize_processing()
            return
        
        self.results = []
        self.total_cost = 0.0
        total_files = len(self.image_files)
        for i, image_path in enumerate(self.image_files):
            self.update_status(f"Processing image {i+1} of {total_files}: {os.path.basename(image_path)}")
            base64_image = self._encode_image(image_path)
            if not base64_image:
                self.results.append(("Error encoding file", "N/A", 0.0))
                continue
            transcription, translation, cost = self._get_transcription_and_translation(base64_image, image_path, api_key)
            self.results.append((transcription, translation, cost))
            self.total_cost += cost

        self.current_result_index = 0
        if self.results:
            self._display_result(0)
        self.update_status(f"Processing complete. Total cost: ${self.total_cost:.4f}")
        self._finalize_processing()

    def _finalize_processing(self):
        """Re-enables UI controls after processing is finished."""
        self.process_button.configure(state="normal")
        self.select_button.configure(state="normal")

    def _encode_image(self, image_path: str) -> str | None:
        """Encodes an image file to a base64 string."""
        try:
            with open(image_path, "rb") as image_file:
                return base64.b64encode(image_file.read()).decode('utf-8')
        except Exception as e:
            self.update_status(f"Error encoding {os.path.basename(image_path)}: {e}")
            return None

    def _get_mime_type(self, image_path: str) -> str:
        """Returns the MIME type based on file extension."""
        ext = Path(image_path).suffix.lower()
        mime_types = {
            '.png': 'image/png',
            '.jpg': 'image/jpeg',
            '.jpeg': 'image/jpeg',
            '.gif': 'image/gif',
            '.bmp': 'image/bmp',
            '.webp': 'image/webp'
        }
        return mime_types.get(ext, 'image/jpeg')

    def _get_transcription_and_translation(self, base64_image: str, image_path: str, api_key: str) -> tuple[str, str, float]:
        """Sends the image to the OpenRouter API and returns the transcription, translation, and cost."""
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        
        mime_type = self._get_mime_type(image_path)
        should_translate = self.translate_var.get()
        
        if should_translate:
            prompt = """You are an expert OCR assistant specialized in extracting ALL text and data from documents, including price lists, invoices, receipts, tables, and mixed-language content (Khmer and English).

CRITICAL: Extract EVERYTHING visible on the page. Do NOT skip tables, figures, or any content.

TRANSCRIPTION - PART 1: Extract all text exactly as it appears.

FORMATTING RULES:
1. TABLES: Convert any visible tables to a clear text format:
   - Use pipe characters (|) to separate columns
   - Put each row on a new line
   - Align columns for readability
   - Example:
     | Item Name        | Qty | Price    |
     |------------------|-----|----------|
     | Product A        | 10  | $5.00    |
     | Product B        | 5   | $12.50   |

2. LISTS: Each item on its own line with proper indentation if nested

3. PARAGRAPHS: Keep as continuous text with proper line breaks between paragraphs

4. HEADERS/TITLES: Preserve with clear separation

5. Numbers and amounts: Keep exactly as shown (prices, quantities, etc.)

6. Languages: Preserve Khmer and English text exactly as it appears, clearly marked if mixed

IMPORTANT: 
- Do NOT skip any content visible on the page
- Do NOT summarize - extract verbatim
- Do NOT add commentary or explanations
- Preserve ALL structural elements (boxes, lines, spacing that indicates organization)
- If any table content exists, MUST be included and properly formatted

TRANSLATION - PART 2: After providing complete transcription, add a line with exactly '---TRANSLATION---' and then provide a complete English translation, maintaining the same formatting structure (tables remain as tables with columns, lists remain as lists, paragraphs remain as paragraphs)."""
        else:
            prompt = """You are an expert OCR assistant specialized in extracting ALL text and data from documents, including price lists, invoices, receipts, tables, and mixed-language content (Khmer and English).

CRITICAL: Extract EVERYTHING visible on the page. Do NOT skip tables, figures, or any content.

FORMATTING RULES:
1. TABLES: Convert any visible tables to a clear text format:
   - Use pipe characters (|) to separate columns
   - Put each row on a new line
   - Align columns for readability
   - Example:
     | Item Name        | Qty | Price    |
     |------------------|-----|----------|
     | Product A        | 10  | $5.00    |
     | Product B        | 5   | $12.50   |

2. LISTS: Each item on its own line with proper indentation if nested

3. PARAGRAPHS: Keep as continuous text with proper line breaks between paragraphs

4. HEADERS/TITLES: Preserve with clear separation

5. Numbers and amounts: Keep exactly as shown (prices, quantities, etc.)

6. Languages: Preserve Khmer and English text exactly as it appears, clearly marked if mixed

IMPORTANT: 
- Do NOT skip any content visible on the page
- Do NOT summarize - extract verbatim
- Do NOT add commentary or explanations
- Preserve ALL structural elements (boxes, lines, spacing that indicates organization)
- If any table content exists, MUST be included and properly formatted"""

        payload = {
            "model": self.selected_model.get(),
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{base64_image}"}}
                    ]
                }
            ],
            "max_tokens": 4096,
            "temperature": 0.1,
        }

        try:
            response = requests.post(self.openrouter_url, headers=headers, json=payload, timeout=90)
            response.raise_for_status()
            response_data = response.json()
            content = response_data['choices'][0]['message']['content']
            
            # Calculate cost based on token usage
            model_id = self.selected_model.get()
            model_info = self.models[model_id]
            input_tokens = response_data['usage'].get('prompt_tokens', 0)
            output_tokens = response_data['usage'].get('completion_tokens', 0)
            cost = (input_tokens * model_info['input'] + output_tokens * model_info['output']) / 1_000_000
            
            if should_translate and "---TRANSLATION---" in content:
                parts = content.split("---TRANSLATION---", 1)
                return parts[0].strip(), parts[1].strip(), cost
            else:
                return content.strip(), "Translation not requested." if not should_translate else "Model did not provide a translation.", cost
        except requests.exceptions.RequestException as e:
            return f"API Error: {e}", f"API Error: {e}", 0.0
        except (KeyError, IndexError) as e:
            return "Error parsing API response.", "Error parsing API response.", 0.0

    # --- Helper Methods ---

    def update_status(self, message: str):
        """Updates the status bar text safely from any thread."""
        self.status_bar.configure(text=message)

    def _insert_result(self, original, translated):
        """Inserts the result into the textboxes."""
        self.original_text.configure(state="normal")
        self.original_text.delete("1.0", "end")
        self.original_text.insert("1.0", original)
        self.original_text.configure(state="disabled")
        
        self.translated_text.configure(state="normal")
        self.translated_text.delete("1.0", "end")
        self.translated_text.insert("1.0", translated)
        self.translated_text.configure(state="disabled")
        
        # Enable copy buttons
        self.copy_original_button.configure(state="normal")
        if self.translate_var.get():
            self.copy_translated_button.configure(state="normal")

    def _display_result(self, index: int):
        """Displays a result at the given index with navigation controls."""
        if not self.results or index < 0 or index >= len(self.results):
            return
        
        self.current_result_index = index
        original, translated, cost = self.results[index]
        
        self.original_text.configure(state="normal")
        self.original_text.delete("1.0", "end")
        self.original_text.insert("1.0", original)
        self.original_text.configure(state="disabled")
        
        self.translated_text.configure(state="normal")
        self.translated_text.delete("1.0", "end")
        self.translated_text.insert("1.0", translated)
        self.translated_text.configure(state="disabled")
        
        # Update navigation label - simplified format
        nav_text = f"{index + 1} of {len(self.results)}"
        self.nav_label.configure(text=nav_text)
        
        # Update arrow buttons
        if len(self.results) > 1:
            self.left_arrow_button.configure(state="normal" if index > 0 else "disabled")
            self.right_arrow_button.configure(state="normal" if index < len(self.results) - 1 else "disabled")
        else:
            self.left_arrow_button.configure(state="disabled")
            self.right_arrow_button.configure(state="disabled")
        
        # Enable copy buttons
        self.copy_original_button.configure(state="normal")
        if self.translate_var.get():
            self.copy_translated_button.configure(state="normal")

    def _navigate_previous(self):
        """Navigate to the previous image result."""
        if self.current_result_index > 0:
            self._display_result(self.current_result_index - 1)

    def _navigate_next(self):
        """Navigate to the next image result."""
        if self.current_result_index < len(self.results) - 1:
            self._display_result(self.current_result_index + 1)

    def _copy_from_textbox(self, textbox_type: str):
        """Copies text from the specified textbox to the clipboard."""
        if textbox_type == "original":
            text_to_copy = self.original_text.get("1.0", "end").strip()
        elif textbox_type == "translated":
            text_to_copy = self.translated_text.get("1.0", "end").strip()
        else:
            return
            
        if text_to_copy:
            self.clipboard_clear()
            self.clipboard_append(text_to_copy)
            self.update_status(f"Copied {textbox_type} text to clipboard.")
        else:
            self.update_status(f"No {textbox_type} text to copy.")


# --- Application Entry Point ---

if __name__ == "__main__":
    if not os.environ.get("OPENROUTER_API_KEY"):
         print("WARNING: OPENROUTER_API_KEY environment variable not set.")
         print("The app will use the hardcoded key, which might not be valid.")
         print("For best results, set your API key as an environment variable.")

    app = KhmerOCRApp()
    app.mainloop()
