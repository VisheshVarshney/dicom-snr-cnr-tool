#!/usr/bin/env python3
"""
DICOM SNR/CNR Analysis Tool - Spine MRI
Processes DICOM images, allows ROI marking for disc and CSF regions,
and calculates Signal-to-Noise Ratio (SNR) and Contrast-to-Noise Ratio (CNR).
Designed for comparing 2D/3D AI-assisted compressed sensing with conventional MRI.
"""

import os
import sys
import numpy as np
import pydicom
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from PIL import Image, ImageTk
import pandas as pd
from datetime import datetime

def _dependency_help_text() -> str:
    return (
        "Missing Python dependencies.\n\n"
        "Install with:\n"
        "  pip install -r requirements.txt\n\n"
        "Or manually:\n"
        "  pip install pydicom pillow pandas numpy openpyxl\n"
    )


class ROI:
    """Represents a Region of Interest (circular or ellipsoid)"""
    def __init__(self, center_x, center_y, radius_x, radius_y=None, roi_type='lesion', roi_id=None):
        self.center_x = center_x
        self.center_y = center_y
        self.radius_x = radius_x
        self.radius_y = radius_y if radius_y else radius_x  # Circular if not specified
        self.roi_type = roi_type  # 'lesion' or 'noise'
        self.roi_id = roi_id  # For multiple lesions
    
    def get_mask(self, shape):
        """Generate a boolean mask for this ROI"""
        rows, cols = shape
        y, x = np.ogrid[:rows, :cols]
        mask = ((x - self.center_x) / self.radius_x) ** 2 + \
               ((y - self.center_y) / self.radius_y) ** 2 <= 1
        return mask
    
    def contains_point(self, x, y):
        """Check if a point is inside the ROI"""
        return ((x - self.center_x) / self.radius_x) ** 2 + \
               ((y - self.center_y) / self.radius_y) ** 2 <= 1


class SplashScreen:
    """Loading splash screen"""
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Loading...")
        self.root.overrideredirect(True)  # Remove window decorations
        
        # Get screen dimensions
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        
        # Splash window size
        splash_width = 400
        splash_height = 200
        
        # Center position
        x = (screen_width - splash_width) // 2
        y = (screen_height - splash_height) // 2
        
        self.root.geometry(f"{splash_width}x{splash_height}+{x}+{y}")
        
        # Create frame
        frame = tk.Frame(self.root, bg='#2c3e50', relief='raised', borderwidth=2)
        frame.pack(fill=tk.BOTH, expand=True)
        
        # Title
        title_label = tk.Label(frame, text="Lumbar Spine MRI\nSNR/CNR Analysis Tool", 
                               font=('Arial', 16, 'bold'), bg='#2c3e50', fg='white')
        title_label.pack(pady=(30, 10))
        
        # Loading message
        self.loading_label = tk.Label(frame, text="Initializing...", 
                                     font=('Arial', 10), bg='#2c3e50', fg='#ecf0f1')
        self.loading_label.pack(pady=10)
        
        # Progress bar
        self.progress = ttk.Progressbar(frame, mode='indeterminate', length=300)
        self.progress.pack(pady=10)
        self.progress.start(10)
        
        self.root.update()
    
    def update_status(self, message):
        """Update loading message"""
        self.loading_label.config(text=message)
        self.root.update()
    
    def close(self):
        """Close splash screen"""
        self.progress.stop()
        self.root.destroy()


class DICOMAnalyzer(tk.Tk):
    """Main application for DICOM analysis with ROI marking"""
    
    def __init__(self):
        super().__init__()
        
        self.title("Lumbar Spine MRI - SNR/CNR Analysis Tool")
        self.geometry("1400x900")
        
        # Data structures
        self.root_dir = None
        self.patient_data = []  # List of patient scan data
        self.filtered_data = []  # Filtered list based on dropdowns
        self.current_patient_idx = 0
        self.current_scan_idx = 0
        self.current_image = None
        self.current_dicom = None
        self.photo_image = None
        self.scale_factor = 1.0
        
        # ROI tracking - Multiple disc ROIs allowed
        self.rois = []  # Current image's ROIs
        self.lesion_rois = []  # Multiple disc ROIs (stored in lesion list for legacy reasons)
        self.noise_roi = None
        self.drawing_roi = False
        self.roi_start_x = None
        self.roi_start_y = None
        self.temp_roi = None
        self.roi_mode = 'lesion'  # 'lesion' or 'noise'
        
        # Results storage
        self.results = []
        
        # UI Setup
        self.setup_ui()
        
        # Schedule initialization after window is shown
        self.after(100, self.post_init)
        
    def setup_ui(self):
        """Setup the user interface"""
        # Top control panel
        control_frame = ttk.Frame(self)
        control_frame.pack(side=tk.TOP, fill=tk.X, padx=5, pady=5)
        
        ttk.Button(control_frame, text="Select Root Directory", 
                  command=self.select_directory).pack(side=tk.LEFT, padx=5)
        
        self.dir_label = ttk.Label(control_frame, text="No directory selected")
        self.dir_label.pack(side=tk.LEFT, padx=10)
        
        # Main content area
        content_frame = ttk.Frame(self)
        content_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        # Left panel - Image display
        left_frame = ttk.Frame(content_frame)
        left_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        # Canvas for DICOM image
        self.canvas = tk.Canvas(left_frame, bg='black', cursor='cross')
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind('<Button-1>', self.on_mouse_down)
        self.canvas.bind('<B1-Motion>', self.on_mouse_drag)
        self.canvas.bind('<ButtonRelease-1>', self.on_mouse_up)
        
        # Right panel - Controls and info
        right_frame = ttk.Frame(content_frame, width=250)
        right_frame.pack(side=tk.RIGHT, fill=tk.Y, padx=(5, 0))
        right_frame.pack_propagate(False)
        
        # Bind mouse wheel for image navigation
        self.bind_all('<MouseWheel>', self.on_mousewheel_navigate)
        
        # Patient info
        info_frame = ttk.LabelFrame(right_frame, text="Current Image Info")
        info_frame.pack(fill=tk.X, pady=3, padx=5)
        
        self.info_text = tk.Text(info_frame, height=5, wrap=tk.WORD)
        self.info_text.pack(fill=tk.X, padx=5, pady=3)
        
        # ROI controls
        roi_frame = ttk.LabelFrame(right_frame, text="ROI Controls")
        roi_frame.pack(fill=tk.X, pady=3, padx=5)
        
        ttk.Label(roi_frame, text="Draw ROI for:").pack(anchor=tk.W, padx=5, pady=1)
        
        self.roi_mode_var = tk.StringVar(value='lesion')
        ttk.Radiobutton(roi_frame, text="L4–L5 disc (Signal)", variable=self.roi_mode_var, 
                       value='lesion', command=self.update_roi_mode).pack(anchor=tk.W, padx=20, pady=1)
        ttk.Radiobutton(roi_frame, text="CSF at L4 level (Reference)", variable=self.roi_mode_var, 
                       value='noise', command=self.update_roi_mode).pack(anchor=tk.W, padx=20, pady=1)
        
        ttk.Separator(roi_frame, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=2)
        
        ttk.Label(roi_frame, text="Instructions:", font=('Arial', 8, 'bold')).pack(anchor=tk.W, padx=5, pady=1)
        ttk.Label(roi_frame, text="• Click and drag to draw ROI\n• Multiple disc ROIs allowed\n• Delete: Select + Del key", 
                 wraplength=220, justify=tk.LEFT, font=('Arial', 7)).pack(anchor=tk.W, padx=5, pady=1)
        
        # ROI list
        ttk.Label(roi_frame, text="Current ROIs:").pack(anchor=tk.W, padx=5, pady=(2, 1))
        self.roi_listbox = tk.Listbox(roi_frame, height=3)
        self.roi_listbox.pack(fill=tk.X, padx=5, pady=1)
        self.roi_listbox.bind('<Delete>', self.delete_selected_roi)
        
        ttk.Button(roi_frame, text="Clear All ROIs", 
                  command=self.clear_all_rois).pack(pady=2)
        
        # Navigation
        nav_frame = ttk.LabelFrame(right_frame, text="Navigation")
        nav_frame.pack(fill=tk.X, pady=3, padx=5)
        
        # Patient filter
        ttk.Label(nav_frame, text="Filter by Patient:").pack(anchor=tk.W, padx=5, pady=(2, 1))
        self.patient_filter_var = tk.StringVar(value="All Patients")
        self.patient_combo = ttk.Combobox(nav_frame, textvariable=self.patient_filter_var, 
                                         state='readonly')
        self.patient_combo.pack(fill=tk.X, padx=5, pady=1)
        self.patient_combo.bind('<<ComboboxSelected>>', self.on_patient_selected)
        
        # Scan type filter
        ttk.Label(nav_frame, text="Filter by Scan Type:").pack(anchor=tk.W, padx=5, pady=(2, 1))
        self.scan_filter_var = tk.StringVar(value="All Scan Types")
        self.scan_combo = ttk.Combobox(nav_frame, textvariable=self.scan_filter_var, 
                                      state='readonly')
        self.scan_combo.pack(fill=tk.X, padx=5, pady=1)
        self.scan_combo.bind('<<ComboboxSelected>>', self.apply_filters)
        
        ttk.Separator(nav_frame, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=2)
        
        self.progress_label = ttk.Label(nav_frame, text="0/0")
        self.progress_label.pack(pady=1)
        
        ttk.Button(nav_frame, text="◀ Previous", 
                  command=self.previous_image).pack(fill=tk.X, padx=5, pady=1)
        ttk.Button(nav_frame, text="Next ▶", 
                  command=self.next_image).pack(fill=tk.X, padx=5, pady=1)
        
        ttk.Separator(nav_frame, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=2)
        
        ttk.Button(nav_frame, text="Skip Image", 
                  command=self.skip_image).pack(fill=tk.X, padx=5, pady=1)
        
        # Results
        results_frame = ttk.LabelFrame(right_frame, text="Actions")
        results_frame.pack(fill=tk.X, pady=3, padx=5)
        
        ttk.Button(results_frame, text="Export to Excel", 
                  command=self.export_results).pack(fill=tk.X, padx=5, pady=1)
        
        ttk.Button(results_frame, text="View Results", 
                  command=self.view_results).pack(fill=tk.X, padx=5, pady=1)
        
        # Bind keyboard shortcuts
        self.bind('<Delete>', lambda e: self.delete_selected_roi(e))
        self.bind('<Right>', lambda e: self.next_image())
        self.bind('<Left>', lambda e: self.previous_image())

    def post_init(self):
        """Called after window is fully initialized"""
        # This ensures canvas and other widgets are ready
        pass
        
    def update_roi_mode(self):
        """Update the ROI drawing mode"""
        self.roi_mode = self.roi_mode_var.get()
    
    def on_mousewheel_navigate(self, event):
        if event.delta > 0:  # Scroll up = previous image
            self.previous_image()
        else:  # Scroll down = next/skip image
            self.skip_image()
    
    def select_directory(self):
        """Select the root directory containing patient data"""
        directory = filedialog.askdirectory(title="Select Root Directory with Patient Data")
        if directory:
            self.root_dir = directory
            self.dir_label.config(text=f"Directory: {os.path.basename(directory)}")
            self.scan_directory()
            
    def scan_directory(self):
        """Scan the directory structure and find all DICOM files - Accepts ALL sequences"""
        self.patient_data = []
        
        root_path = Path(self.root_dir)
        
        # Find all date folders (YYYYMMDD format)
        for date_folder in sorted(root_path.iterdir()):
            if not date_folder.is_dir():
                continue
                
            # Look for patient folders within date folders
            for patient_folder in sorted(date_folder.iterdir()):
                if not patient_folder.is_dir():
                    continue
                    
                patient_name = patient_folder.name
                
                # Look for ALL scan folders - no filtering
                for scan_folder in patient_folder.iterdir():
                    if not scan_folder.is_dir():
                        continue
                    
                    folder_name = scan_folder.name
                    dicom_files = self.find_dicom_files(scan_folder)
                    
                    if dicom_files:
                        for dicom_file in dicom_files:
                            self.patient_data.append({
                                'patient_name': patient_name,
                                'scan_type': folder_name,
                                'file_path': dicom_file,
                                'lesion_rois': [],
                                'noise_roi': None,
                                'results': []
                            })
        
        if self.patient_data:
            messagebox.showinfo("Success", 
                              f"Found {len(self.patient_data)} DICOM images across {len(set(d['patient_name'] for d in self.patient_data))} patients")
            
            # Populate filter dropdowns
            self.populate_filters()
            
            # Initialize filtered data
            self.filtered_data = self.patient_data.copy()
            self.current_patient_idx = 0
            self.load_current_image()
        else:
            messagebox.showwarning("No Data", "No DICOM files found in the specified directory structure")
    
    def find_dicom_files(self, folder):
        """Find all DICOM files in a folder"""
        dicom_files = []
        for file in folder.iterdir():
            if file.is_file():
                # Try to read as DICOM
                try:
                    pydicom.dcmread(str(file), stop_before_pixels=True)
                    dicom_files.append(file)
                except:
                    # Not a DICOM file
                    pass
        return sorted(dicom_files)
    
    def populate_filters(self):
        """Populate the filter dropdowns with unique values"""
        if not self.patient_data:
            return
        
        # Get current patient and scan type (if data exists)
        current_patient = None
        current_scan = None
        if self.filtered_data and self.current_patient_idx < len(self.filtered_data):
            current_data = self.filtered_data[self.current_patient_idx]
            current_patient = current_data['patient_name']
            current_scan = current_data['scan_type']
        
        # Get unique patients
        patients = sorted(set(d['patient_name'] for d in self.patient_data))
        patient_list = ["All Patients"] + patients
        self.patient_combo['values'] = patient_list
        
        # Set default to current patient or first patient
        if current_patient:
            self.patient_combo.set(current_patient)
        elif patients:
            self.patient_combo.set(patients[0])
        else:
            self.patient_combo.set("All Patients")
        
        # Update scan types based on selected patient
        self.update_scan_types()
        
        # Set default scan type
        if current_scan and current_scan in self.scan_combo['values']:
            self.scan_combo.set(current_scan)
    
    def update_scan_types(self, event=None):
        """Update scan type dropdown based on selected patient"""
        selected_patient = self.patient_filter_var.get()
        
        # Get scan types for the selected patient
        if selected_patient == "All Patients":
            scan_types = sorted(set(d['scan_type'] for d in self.patient_data))
        else:
            scan_types = sorted(set(d['scan_type'] for d in self.patient_data 
                                   if d['patient_name'] == selected_patient))
        
        scan_list = ["All Scan Types"] + scan_types
        
        # Remember current selection
        current_scan = self.scan_filter_var.get()
        
        # Update dropdown
        self.scan_combo['values'] = scan_list
        
        # Set to current scan if still valid, otherwise default to first
        if current_scan in scan_list:
            self.scan_combo.set(current_scan)
        elif scan_types:
            self.scan_combo.set(scan_types[0])
        else:
            self.scan_combo.set("All Scan Types")
    
    def on_patient_selected(self, event=None):
        """Handle patient selection - update scan types then apply filters"""
        self.update_scan_types()
        self.apply_filters()
    
    def apply_filters(self, event=None):
        """Apply the selected filters and reload the current image"""
        if not self.patient_data:
            return
        
        selected_patient = self.patient_filter_var.get()
        selected_scan = self.scan_filter_var.get()
        
        # Filter data
        self.filtered_data = []
        for data in self.patient_data:
            # Check patient filter
            if selected_patient != "All Patients" and data['patient_name'] != selected_patient:
                continue
            
            # Check scan type filter
            if selected_scan != "All Scan Types" and data['scan_type'] != selected_scan:
                continue
            
            self.filtered_data.append(data)
        
        # Reset to first filtered item
        if self.filtered_data:
            self.current_patient_idx = 0
            self.load_current_image()
        else:
            messagebox.showinfo("No Results", "No images match the selected filters")
            # Reset filters
            self.patient_filter_var.set("All Patients")
            self.scan_filter_var.set("All Scan Types")
            self.filtered_data = self.patient_data.copy()
            self.current_patient_idx = 0
            self.load_current_image()
    
    def load_current_image(self):
        """Load and display the current DICOM image"""
        if not self.filtered_data or self.current_patient_idx >= len(self.filtered_data):
            return
        
        current_data = self.filtered_data[self.current_patient_idx]
        
        try:
            # Load DICOM
            self.current_dicom = pydicom.dcmread(str(current_data['file_path']))
            pixel_array = self.current_dicom.pixel_array
            
            # Normalize to 0-255
            if pixel_array.max() > pixel_array.min():
                normalized = ((pixel_array - pixel_array.min()) / 
                            (pixel_array.max() - pixel_array.min()) * 255).astype(np.uint8)
            else:
                normalized = np.zeros_like(pixel_array, dtype=np.uint8)
            
            self.current_image = normalized
            
            # Load existing ROIs if any
            self.lesion_rois = current_data.get('lesion_rois', [])
            self.noise_roi = current_data.get('noise_roi')
            
            self.rois = []
            self.rois.extend(self.lesion_rois)
            if self.noise_roi:
                self.rois.append(self.noise_roi)
            
            self.display_image()
            self.update_info()
            self.update_roi_list()
            self.update_filter_selections()
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to load DICOM: {str(e)}")
    
    def update_filter_selections(self):
        """Update filter dropdowns to match current image"""
        if not self.filtered_data or self.current_patient_idx >= len(self.filtered_data):
            return
        
        current_data = self.filtered_data[self.current_patient_idx]
        
        # Update patient selection
        if current_data['patient_name'] in self.patient_combo['values']:
            self.patient_combo.set(current_data['patient_name'])
            # Update scan types for this patient
            self.update_scan_types()
        
        # Update scan type selection
        if current_data['scan_type'] in self.scan_combo['values']:
            self.scan_combo.set(current_data['scan_type'])
    
    def display_image(self):
        """Display the current image on canvas"""
        if self.current_image is None:
            return
        
        # Convert to PIL Image
        pil_image = Image.fromarray(self.current_image)
        
        # Scale to fit canvas
        canvas_width = self.canvas.winfo_width()
        canvas_height = self.canvas.winfo_height()
        
        if canvas_width > 1 and canvas_height > 1:
            img_width, img_height = pil_image.size
            scale_x = canvas_width / img_width
            scale_y = canvas_height / img_height
            self.scale_factor = min(scale_x, scale_y) * 0.95
            
            new_width = int(img_width * self.scale_factor)
            new_height = int(img_height * self.scale_factor)
            
            pil_image = pil_image.resize((new_width, new_height), Image.Resampling.LANCZOS)
        
        self.photo_image = ImageTk.PhotoImage(pil_image)
        
        # Clear canvas and display image
        self.canvas.delete('all')
        self.canvas.create_image(canvas_width // 2, canvas_height // 2, 
                                image=self.photo_image, anchor=tk.CENTER)
        
        # Draw ROIs
        self.draw_rois()
    
    def draw_rois(self):
        """Draw all ROIs on the canvas"""
        canvas_width = self.canvas.winfo_width()
        canvas_height = self.canvas.winfo_height()
        
        if canvas_width <= 1 or self.current_image is None:
            return
        
        img_height, img_width = self.current_image.shape
        scaled_width = int(img_width * self.scale_factor)
        scaled_height = int(img_height * self.scale_factor)
        
        offset_x = (canvas_width - scaled_width) // 2
        offset_y = (canvas_height - scaled_height) // 2
        
        for roi in self.rois:
            cx = roi.center_x * self.scale_factor + offset_x
            cy = roi.center_y * self.scale_factor + offset_y
            rx = roi.radius_x * self.scale_factor
            ry = roi.radius_y * self.scale_factor
            
            color = 'red' if roi.roi_type == 'lesion' else 'blue'
            
            self.canvas.create_oval(cx - rx, cy - ry, cx + rx, cy + ry,
                                   outline=color, width=2, tags='roi')
            
            label = roi.roi_id if roi.roi_id else roi.roi_type.upper()
            self.canvas.create_text(cx, cy - ry - 15, text=label,
                                   fill=color, tags='roi', font=('Arial', 9, 'bold'))
    
    def on_mouse_down(self, event):
        """Handle mouse button press"""
        if self.current_image is None:
            return
        
        # Convert canvas coordinates to image coordinates
        img_x, img_y = self.canvas_to_image_coords(event.x, event.y)
        
        if img_x is not None:
            self.drawing_roi = True
            self.roi_start_x = img_x
            self.roi_start_y = img_y

            # If we're placing the reference (CSF) ROI, force its size to match the
            # most recent signal (disc) ROI. User only needs to position it.
            if self.roi_mode == 'noise' and self.lesion_rois:
                ref_size_roi = self.lesion_rois[-1]
                self.temp_roi = ROI(
                    center_x=img_x,
                    center_y=img_y,
                    radius_x=ref_size_roi.radius_x,
                    radius_y=ref_size_roi.radius_y,
                    roi_type=self.roi_mode
                )
                self.display_image()
                self.draw_temp_roi()
    
    def on_mouse_drag(self, event):
        """Handle mouse drag"""
        if not self.drawing_roi or self.current_image is None:
            return
        
        img_x, img_y = self.canvas_to_image_coords(event.x, event.y)
        
        if img_x is not None:
            # Reference ROI (CSF): fixed size, drag only repositions
            if self.roi_mode == 'noise' and self.lesion_rois:
                if self.temp_roi is None:
                    ref_size_roi = self.lesion_rois[-1]
                    self.temp_roi = ROI(
                        center_x=img_x,
                        center_y=img_y,
                        radius_x=ref_size_roi.radius_x,
                        radius_y=ref_size_roi.radius_y,
                        roi_type=self.roi_mode
                    )
                else:
                    self.temp_roi.center_x = img_x
                    self.temp_roi.center_y = img_y
            else:
                # Signal ROI (disc): drag defines size
                radius_x = abs(img_x - self.roi_start_x)
                radius_y = abs(img_y - self.roi_start_y)
                center_x = (self.roi_start_x + img_x) / 2
                center_y = (self.roi_start_y + img_y) / 2
                self.temp_roi = ROI(center_x, center_y, radius_x, radius_y, self.roi_mode)
            
            # Redraw
            self.display_image()
            self.draw_temp_roi()
    
    def draw_temp_roi(self):
        """Draw the temporary ROI being drawn"""
        if self.temp_roi is None:
            return
        
        canvas_width = self.canvas.winfo_width()
        canvas_height = self.canvas.winfo_height()
        img_height, img_width = self.current_image.shape
        scaled_width = int(img_width * self.scale_factor)
        scaled_height = int(img_height * self.scale_factor)
        
        offset_x = (canvas_width - scaled_width) // 2
        offset_y = (canvas_height - scaled_height) // 2
        
        cx = self.temp_roi.center_x * self.scale_factor + offset_x
        cy = self.temp_roi.center_y * self.scale_factor + offset_y
        rx = self.temp_roi.radius_x * self.scale_factor
        ry = self.temp_roi.radius_y * self.scale_factor
        
        color = 'yellow'
        
        self.canvas.create_oval(cx - rx, cy - ry, cx + rx, cy + ry,
                               outline=color, width=2, dash=(5, 5), tags='temp_roi')
    
    def on_mouse_up(self, event):
        """Handle mouse button release - Allow multiple disc ROIs"""
        if not self.drawing_roi or self.temp_roi is None:
            return
        
        # Add the ROI based on type
        if self.temp_roi.roi_type == 'lesion':
            # Allow multiple lesion ROIs
            disc_id = f'Disc_{len(self.lesion_rois) + 1}'
            self.temp_roi.roi_id = disc_id
            self.lesion_rois.append(self.temp_roi)
            self.rois.append(self.temp_roi)
                
        else:  # noise
            if self.noise_roi:
                self.rois.remove(self.noise_roi)
            self.noise_roi = self.temp_roi
            self.noise_roi.roi_id = 'CSF'
            self.rois.append(self.noise_roi)
        
        self.temp_roi = None
        self.drawing_roi = False
        
        self.display_image()
        self.update_roi_list()
    
    def canvas_to_image_coords(self, canvas_x, canvas_y):
        """Convert canvas coordinates to image coordinates"""
        if self.current_image is None:
            return None, None
        
        canvas_width = self.canvas.winfo_width()
        canvas_height = self.canvas.winfo_height()
        
        img_height, img_width = self.current_image.shape
        scaled_width = int(img_width * self.scale_factor)
        scaled_height = int(img_height * self.scale_factor)
        
        offset_x = (canvas_width - scaled_width) // 2
        offset_y = (canvas_height - scaled_height) // 2
        
        img_x = (canvas_x - offset_x) / self.scale_factor
        img_y = (canvas_y - offset_y) / self.scale_factor
        
        # Check bounds
        if 0 <= img_x < img_width and 0 <= img_y < img_height:
            return img_x, img_y
        return None, None
    
    def update_info(self):
        """Update the information display"""
        if not self.filtered_data or self.current_patient_idx >= len(self.filtered_data):
            return
        
        current_data = self.filtered_data[self.current_patient_idx]
        
        info = f"Patient: {current_data['patient_name']}\n"
        info += f"Scan: {current_data['scan_type']}\n"
        info += f"Image: {self.current_patient_idx + 1}/{len(self.filtered_data)}\n"
        info += f"\nROIs: {len(self.lesion_rois)} disc {1 if self.noise_roi else 0} CSF"
        
        if current_data.get('results'):
            info += f"\n✓ Analyzed ({len(current_data['results'])} disc ROI(s))"
        
        self.info_text.delete('1.0', tk.END)
        self.info_text.insert('1.0', info)
        
        self.progress_label.config(text=f"{self.current_patient_idx + 1} / {len(self.filtered_data)}")
    
    def update_roi_list(self):
        """Update the ROI listbox"""
        self.roi_listbox.delete(0, tk.END)
        
        for roi in self.rois:
            display_text = f"{roi.roi_id}: ({roi.center_x:.0f}, {roi.center_y:.0f})"
            self.roi_listbox.insert(tk.END, display_text)
    
    def delete_selected_roi(self, event=None):
        """Delete the selected ROI"""
        selection = self.roi_listbox.curselection()
        if selection:
            idx = selection[0]
            roi = self.rois[idx]
            
            if roi.roi_type == 'lesion':
                self.lesion_rois.remove(roi)
            else:
                self.noise_roi = None
            
            self.rois.remove(roi)
            self.display_image()
            self.update_roi_list()
            self.update_info()
    
    def clear_all_rois(self):
        """Clear all ROIs"""
        self.rois = []
        self.lesion_rois = []
        self.noise_roi = None
        self.display_image()
        self.update_roi_list()
        self.update_info()
    
    def calculate_snr_cnr(self):
        """Calculate SNR and CNR for disc ROIs vs CSF ROI (paper method)."""
        if not self.lesion_rois or not self.noise_roi or self.current_image is None:
            return None
        
        eps = 1e-10
        
        # ROI₂: CSF at L4 level
        csf_mask = self.noise_roi.get_mask(self.current_image.shape)
        csf_pixels = self.current_image[csf_mask]
        if csf_pixels.size == 0:
            return None
        
        si_csf = float(np.mean(csf_pixels))
        sd_csf = float(np.std(csf_pixels))
        if sd_csf == 0:
            sd_csf = eps
        
        # SNR for CSF ROI (mean / SD within ROI)
        snr_csf = si_csf / sd_csf
        
        # Calculate metrics for each disc ROI (ROI₁)
        results = []
        for lesion_roi in self.lesion_rois:
            disc_mask = lesion_roi.get_mask(self.current_image.shape)
            disc_pixels = self.current_image[disc_mask]
            if disc_pixels.size == 0:
                continue
            
            si_disc = float(np.mean(disc_pixels))
            sd_disc = float(np.std(disc_pixels))
            if sd_disc == 0:
                sd_disc = eps
            
            # SNR per ROI (paper method): mean / SD (noise estimated within ROI)
            snr_disc = si_disc / sd_disc
            
            # CNR between disc and CSF:
            # |SI_disc - SI_csf| / sqrt(SD_disc^2 + SD_csf^2)
            pooled_noise = float(np.sqrt(sd_disc ** 2 + sd_csf ** 2))
            if pooled_noise == 0:
                pooled_noise = eps
            cnr_disc_csf = abs(si_disc - si_csf) / pooled_noise
            
            results.append({
                'lesion_id': lesion_roi.roi_id,
                'snr': snr_disc,
                'cnr': cnr_disc_csf,
                # Legacy field names kept for compatibility with the rest of the UI/export
                'signal_mean': si_disc,
                'noise_mean': si_csf,
                'sd': pooled_noise,
                # New explicit fields
                'si_disc': si_disc,
                'sd_disc': sd_disc,
                'si_csf': si_csf,
                'sd_csf': sd_csf,
                'snr_disc': snr_disc,
                'snr_csf': snr_csf,
                'cnr_disc_csf': cnr_disc_csf
            })
        
        return results
    
    def next_image(self):
        """Move to the next image"""
        if not self.filtered_data:
            return
        
        # Check if all required ROIs are marked
        if not self.lesion_rois or not self.noise_roi:
            messagebox.showwarning("ROIs Required", 
                                 f"Please mark:\n• At least 1 Disc ROI (red)\n• 1 CSF ROI (blue)\n\nCurrent: {len(self.lesion_rois)} disc, {1 if self.noise_roi else 0} CSF")
            return
        
        # Calculate metrics for all lesions
        results = self.calculate_snr_cnr()
        
        if results:
            current_data = self.filtered_data[self.current_patient_idx]
            
            # Store ROIs in current data
            current_data['lesion_rois'] = self.lesion_rois.copy()
            current_data['noise_roi'] = self.noise_roi
            current_data['results'] = results
            
            # Store results for each lesion
            for result in results:
                self.results.append({
                    'Patient': current_data['patient_name'],
                    'Scan Type': current_data['scan_type'],
                    'File': current_data['file_path'].name,
                    'Lesion ID': result['lesion_id'],
                    'SNR': result['snr'],
                    'CNR': result['cnr'],
                    # Disc vs CSF explicit exports
                    'SI_Disc': result.get('si_disc', result['signal_mean']),
                    'SD_Disc': result.get('sd_disc', None),
                    'SI_CSF': result.get('si_csf', result['noise_mean']),
                    'SD_CSF': result.get('sd_csf', None),
                    'SNR_Disc': result.get('snr_disc', result['snr']),
                    'SNR_CSF': result.get('snr_csf', None),
                    'CNR_Disc_CSF': result.get('cnr_disc_csf', result['cnr']),
                    # Legacy column names kept for backwards compatibility
                    'Signal_Mean': result['signal_mean'],
                    'Noise_Mean': result['noise_mean'],
                    'SD_Pooled': result['sd']
                })
        
        # Move to next
        if self.current_patient_idx < len(self.filtered_data) - 1:
            self.current_patient_idx += 1
            self.load_current_image()
        else:
            messagebox.showinfo("Complete", f"All images analyzed!\nTotal ROIs: {len(self.results)}")
    
    def previous_image(self):
        """Move to the previous image"""
        if self.current_patient_idx > 0:
            self.current_patient_idx -= 1
            self.load_current_image()
    
    def skip_image(self):
        """Skip the current image without analysis"""
        if self.current_patient_idx < len(self.filtered_data) - 1:
            self.current_patient_idx += 1
            self.load_current_image()
        else:
            messagebox.showinfo("End", "This is the last image")
    
    def view_results(self):
        """View current results in a new window"""
        if not self.results:
            messagebox.showinfo("No Results", "No results to display yet")
            return
        
        # Create results window
        results_window = tk.Toplevel(self)
        results_window.title("Analysis Results")
        results_window.geometry("1000x500")
        
        # Create treeview
        tree_frame = ttk.Frame(results_window)
        tree_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        scrollbar = ttk.Scrollbar(tree_frame)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        columns = ('Patient', 'Scan Type', 'ROI ID', 'SNR_Disc', 'SNR_CSF', 'CNR_Disc_CSF')
        tree = ttk.Treeview(tree_frame, columns=columns, show='headings', 
                           yscrollcommand=scrollbar.set)
        scrollbar.config(command=tree.yview)
        
        for col in columns:
            tree.heading(col, text=col)
            tree.column(col, width=150)
        
        for result in self.results:
            tree.insert('', tk.END, values=(
                result['Patient'],
                result['Scan Type'],
                result['Lesion ID'],
                f"{result.get('SNR_Disc', result['SNR']):.2f}",
                f"{result.get('SNR_CSF', float('nan')):.2f}" if result.get('SNR_CSF') is not None else "NA",
                f"{result.get('CNR_Disc_CSF', result['CNR']):.2f}"
            ))
        
        tree.pack(fill=tk.BOTH, expand=True)
    
    def export_results(self):
        """Export results to Excel"""
        if not self.results:
            messagebox.showinfo("No Results", "No results to export yet")
            return
        
        # Ask for save location
        filename = filedialog.asksaveasfilename(
            defaultextension=".xlsx",
            filetypes=[("Excel files", "*.xlsx"), ("All files", "*.*")],
            initialfile=f"Spine_SNR_CNR_Analysis_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        )
        
        if filename:
            try:
                df = pd.DataFrame(self.results)
                
                with pd.ExcelWriter(filename, engine='openpyxl') as writer:
                    df.to_excel(writer, sheet_name='SNR_CNR_Results', index=False)
                    
                    # Auto-adjust column widths
                    worksheet = writer.sheets['SNR_CNR_Results']
                    for idx, col in enumerate(df.columns):
                        max_length = max(
                            df[col].astype(str).apply(len).max(),
                            len(col)
                        ) + 2
                        worksheet.column_dimensions[chr(65 + idx)].width = max_length
                
                messagebox.showinfo("Success", f"Results exported to:\n{filename}")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to export results:\n{str(e)}")


def main():
    """Main entry point"""
    try:
        # Validate optional deps early with a clear error
        import openpyxl  # noqa: F401
    except Exception:
        try:
            messagebox.showerror("Missing dependencies", _dependency_help_text())
        except Exception:
            print(_dependency_help_text())
        raise
    
    app = DICOMAnalyzer()
    app.mainloop()


if __name__ == "__main__":
    main()