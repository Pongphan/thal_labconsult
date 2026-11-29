# ThalLink Laboratory

ThalLink is a Streamlit research prototype for thalassemia screening, PCR allele review, illustrative inheritance calculations, and blood-smear image segmentation.

## Run locally

Use Python 3.12 and Git LFS for the bundled image segmentation checkpoint.

If a deployment omits the Git LFS object, the first RBC analysis fetches the same checkpoint from this repository. The app verifies its SHA-256 and reuses the verified file on that worker. Linux x86_64 workers use the CPU dependencies declared in `requirements-rbc-cpu.txt`. If the serving environment is missing the inference libraries, the first analysis prepares a private Python environment on that worker. Images and results stay in memory during analysis.

```powershell
git lfs install
git clone https://github.com/Pongphan/thal_labconsult.git
cd thal_labconsult
git lfs pull
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py
```

To verify the installation, run `python -m unittest discover -s tests` from the project directory. This exercises the screening and PCR workflows and runs the bundled checkpoint on a sample smear.

PDF exports normally use the installed ReportLab package. If a Cloud worker receives new app files before installing the PDF dependency, the app can load the official pure-Python wheel from `vendor/` on demand. Its BSD license is included inside the wheel. The SHA-256 of the bundled wheel is `06fce8cb56c83307cfa4909cdf4e6a2ddbb44e5d6ef4d2edca896d7e9769f091`. [ReportLab 4.5.1 on PyPI](https://pypi.org/project/reportlab/4.5.1/#files)

PDF reports embed Sarabun for Thai and Latin text and use the PDF Symbol font for Greek globin notation. The bundled Sarabun fonts include their SIL Open Font License in `vendor/sarabun/OFL.txt`. [Sarabun font files and license](https://github.com/google/fonts/tree/main/ofl/sarabun)

## Modules

- **Home** — module navigation, intended scope, and privacy information.
- **Laboratory Screening** — start with a blank case or load a labeled example. Review the CBC, iron, screening-test, and Hb fraction results, then download a PDF, Markdown, or JSON report. The batch dashboard accepts CSV files.
- **PCR Allele Matching** — individual or couple assessment with manual or CSV input, allele review, virtual gel, and genotype confirmation. Couple assessments include a Punnett square and inheritance probabilities. Export the summary as PDF or JSON.
- **RBC Analysis** — upload a JPG, PNG, TIFF, or BMP smear image up to 10 MB. Choose the minimum confidence and run the bundled YOLO26x segmentation model locally. Review the mask overlay and counts for `class_0` and `class_1`. Download the annotated PNG or a ZIP with individual masks, pixel coordinates, confidence scores, and counts. For multi-frame TIFF files, the app analyzes the first frame.
- **RBC Morphology Atlas** — browse illustrated entries by category or search by Thai and English terms. The Educational Atlas describes identifying features, associated conditions, and look-alikes. The AI Reference Atlas pairs each original GPT illustration with its descriptive metadata. The captions link to [HematologyOutlines](https://hematologyoutlines.com/atlas) and the [ASH Image Bank](https://imagebank.hematology.org/atlas-images).
- **About ThalLink** — project overview, changelog, and configurable team, advisor, and funding details.

Screening reports are tied to the analyzed inputs and thresholds. Changing a sample ID clears its partner details. If the Hb fractions add up to more than the quality limit, the report retains the entered measurements and withholds automated phenotype ranking. Critical Hb findings appear even if demographic data are incomplete. Screening CSV exports include the source line and whether the sample ID was supplied or generated.

PCR controls are recorded for the current evidence and run. An optional `run_id` column identifies the laboratory run. To compare a measured band size, enter the assay method, the laboratory's SOP revision and its accepted range. The report preserves the measurement and the reason for resolving a discrepancy. The panel and reports show the local panel revision and the scope of its most recent review. CAP40_43 requires a documented laboratory interpretation before the inheritance calculation can use it.

RBC Analysis accepts unsigned 16-bit grayscale PNG and TIFF. The result ZIP records intensity conversion, source orientation, analysis dimensions and the detection limit. A warning appears if the model reaches that limit. In the Atlas JSON, `visible_features` describes the selected drawing and `educational_guidance` contains general microscopy tips.

The optional RBC practice image is *Human Blood Smear* by DocImages, released under CC0. The app runs the same local weights on this image and on uploads. [Image source and license](https://commons.wikimedia.org/wiki/File:Human_Blood_Smear.png)

## Architecture

```text
app.py
pages/1_Laboratory_Screening_Test.py
pages/2_PCR_Allele_Matching.py
pages/3_RBC_Analysis.py
pages/4_RBC_Atlas.py
pages/5_About_ThalLink.py
thalab/core.py          Screening calculations and interpretation
thalab/genetics.py      Demonstration allele and inheritance calculations
thalab/rbc_segmentation.py  Local YOLO inference and mask export
model_weight/best.pt   YOLO26x segmentation checkpoint (Ultralytics 8.4.214)
thalab/ml.py            Prototype similarity and ML feature exports
thalab/reporting.py     Direct-download screening reports
thalab/styles.py        Shared ThalLink visual system and navigation
thalab/viz.py           Plotly charts
thalab/project_config.py Editable project details (no patient data)
data/                   Synthetic example CSVs
```

## Privacy and limitations

Streamlit holds case data and uploaded files in session memory. Use **ล้างข้อมูลเซสชัน** in the sidebar to reset the session. Reports download directly to the user's browser.

Thresholds and interpretation text in `thalab/core.py` require review against local SOPs and reference intervals. PCR percentages describe inheritance of the selected genotypes per pregnancy. The RBC counts refer to segmented objects in the submitted image. Clinical interpretation of these outputs requires independent validation.

## Intended use and validation status

ThalLink is a supervised research and demonstration prototype for organizing laboratory findings and supporting review. Its screening scores and interpretations have not been independently validated for standalone clinical use and must not replace laboratory review, local SOPs, reference intervals, or confirmatory testing. See [`docs/clinical_validation_plan.md`](docs/clinical_validation_plan.md) for a proposed expert-led validation process. Validation data must be handled in an institutionally approved environment and should not be committed to this repository.
