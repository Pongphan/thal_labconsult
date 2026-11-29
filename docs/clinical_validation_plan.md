# ThalLink Laboratory validation plan

## Status and intended use

This is a proposed validation plan, not evidence that the application has been clinically validated. ThalLink is currently a supervised research and demonstration prototype. Its scores and interpretations must not be used as stand-alone diagnoses or as a substitute for local laboratory review, SOPs, reference intervals, or confirmatory testing.

No patient-level validation data should be committed to this repository. Use only data whose use has been approved by the responsible institution, de-identified according to its requirements, and handled in an approved environment.

## Review team and reference standard

Before evaluation, appoint laboratory and clinical reviewers with relevant hematology and hemoglobin-analysis expertise. For each case, document the method-specific reference standard and adjudication process. The reference should use the complete laboratory record and confirmatory findings when available; a screening label alone is not a reference diagnosis.

Freeze the application version, threshold configuration, and analysis protocol before evaluating a held-out set. Reviewers should define acceptable performance and handling of uncertain cases before seeing held-out results. Do not tune thresholds on the evaluation set.

## Case coverage

Build a de-identified case matrix that includes, where available:

| Case group | Review focus |
| --- | --- |
| Typical negative and positive screening patterns | Agreement with expert review and confirmatory findings |
| Alpha-thalassemia spectrum, including subtle index patterns | Cases where routine Hb typing may not resolve the pattern |
| Beta-thalassemia and HbE patterns | Fraction interpretation and method-specific limitations |
| Iron deficiency alone and coexisting iron deficiency / thalassemia | Ferritin context and mixed patterns |
| Incomplete, missing, contradictory, or implausible inputs | Missing-data warnings, validation messages, and avoidance of false reassurance |
| Pediatric cases, especially below the configured typing age | Correct withholding of automated ranking where implemented |
| Pregnancy and recent transfusion | Appropriate context warnings and limitations |
| HPLC, CE, and CZE cases | Correct method/subtype handling and fraction availability |
| Critical Hb results and borderline thresholds | Correct flags and referral to the laboratory's critical-result SOP |

Include representative routine cases as well as difficult and ambiguous cases. Determine the needed sample size with the validation team based on the intended evaluation and expected uncertainty; do not infer it from the convenience of the available dataset.

## Evaluation measures

Report results separately for each intended screening pattern and relevant subgroup. At minimum, evaluate:

- Agreement with expert-adjudicated classifications, including sensitivity and specificity where a defensible reference classification exists, with confidence intervals.
- False-negative patterns that could provide inappropriate reassurance and false-positive patterns that could prompt unnecessary follow-up.
- Handling of insufficient or incomplete data, including whether the system correctly withholds ranking.
- Agreement between repeated runs using the same input, software version, and thresholds.
- Output differences by age group, pregnancy context, recent transfusion, and analytical method where case counts permit meaningful review.
- Usability errors: unit entry, missing values, sample association, interpretation of warnings, and report transcription.

Do not describe prototype scores as probabilities. Do not claim diagnostic performance from internal test cases, synthetic examples, or a dataset used to tune the rules.

## Workflow validation checklist

1. Verify the supplied case identifier, measurements, units, method, and source record before analysis.
2. Check the single-case workflow, CSV parsing, duplicate sample IDs, invalid numeric values, and incomplete rows.
3. Confirm that `No result`, `Not performed`, `Unknown`, `Negative`, `Positive`, and `Inconclusive` remain distinct in entry and reports. The current screening formulas intentionally normalize the first three to the existing `Unknown` calculation state; verify that this equivalence is appropriate for each rule while the reported state remains visible in exports.
4. Confirm HPLC versus CE/CZE fraction handling, incomplete fractions, fraction-total warnings, and the retention of original values.
5. Review every alert, status, score, evidence item, recommendation, and exported report against the reference record.
6. Record disagreements, their clinical significance, and the adjudicated explanation. Keep the original result and protocol version for audit within the approved validation environment.
7. Repeat review after any change to code, thresholds, reference intervals, or wording that could affect interpretation.

## Screening and PCR report integrity

Run these cases through the deployed interface with synthetic identifiers. Compare the screen with the downloaded report and record the software revision. Technical regression results and the independent laboratory evaluation have separate records.

| Scenario | Expected observation |
| --- | --- |
| Analyze sample A, edit its Hb, then change its identifier to B | Reports become available after analysis of the edited values. Sample B starts with empty partner details. Confirm the identifier, values and partner in every export. |
| Enter the same critical Hb in the single-case form and a CSV with incomplete demographics | Both workflows show the laboratory's critical review action and identify missing inputs for phenotype ranking. |
| Enter Hb fractions whose sum exceeds the configured quality limit | Both workflows retain measured fractions, flag a transcription or method review and withhold phenotype ranking. An independent critical Hb alert remains visible. |
| Import PCR evidence from a second run after the first run passed QC | Verify the run in the report and confirm that the new result requires its own control review. |
| Select a genotype in conflict with a detected PCR target | Inheritance output requires compatible reviewed evidence. Verify that unresolved, conflicting or incomplete evidence retains its status in the report. |

## RBC segmentation model record

| Item | Bundled implementation |
| --- | --- |
| Checkpoint | Local YOLO26x segmentation model, `model_weight/best.pt`, SHA-256 `17ab672075cc8247fd5cc89bdd55480f3b665f5edac7fe2902081d1a64e03075` |
| Output and unit | One count per nonempty instance mask in the submitted image. The checkpoint exposes `class_0` and `class_1`. Their clinical meanings await verification against the training label definitions. |
| Inference settings | The app analyzes the first image frame. It preserves aspect ratio and reduces the inference image to fit within 640 × 640 pixels. The default confidence threshold is 0.25. A limit of 300 candidates applies before empty mask filtering. |
| Evidence retained | The result ZIP contains the image and model hashes in `summary.json`, the preprocessing record, confidence threshold, limit status, coordinates and class counts. It includes instance scores and mask files. |
| Evidence needed | The project has no verified training cohort description, annotation protocol, patient split manifest, or independent reference counts for the practice image. Obtain these records from the model owner and document any remaining uncertainty about overlap with the evaluation cohort. |

On the bundled practice image (`static/rbc-smear-sample.png`, 787 × 782), a CPU run of this checkpoint produced 21, 2 and 0 masks at thresholds 0.15, 0.25 and 0.50 respectively. All detections were in `class_1`. No run reached the cap. These three observations demonstrate threshold sensitivity for one image. Estimating accuracy requires an expert reference.

### Independent smear evaluation

1. Have two microscopy reviewers agree on the written definitions for both class IDs, the counting unit, edge policy and treatment of overlapping or ambiguous objects. Record the annotation guide revision and resolve differences against the model owner's label definitions.
2. On a development cohort, select the confidence threshold and specify how to match a predicted mask to a reference mask (one-to-one, same class, agreed overlap threshold). Freeze both thresholds and the checkpoint before opening the evaluation cohort.
3. Allocate all slides and fields from one patient to the same cohort. Document site, instrument, stain, image quality and field density. Include independent sites or devices when evaluating transfer to those settings. Report exclusions and the number of patients, slides and fields.
4. Have reviewers independently count and outline cells while blinded to model output. Adjudicate discrepancies and retain both original annotations. For each class report mean absolute count error per field, missed and extra objects, recall, and mask overlap on matched objects. Report the number of zero-detection and capped fields. Show uncertainty with patients as the sampling unit and results by the pre-specified subgroups.

## Paired evaluation in routine workflow

After institutional approval, run the candidate version alongside the laboratory's usual workflow in an approved environment. Staff complete the usual report independently before viewing ThalLink outputs. Capture consecutive eligible cases and reasons for missed or excluded cases. During this study the usual laboratory process determines the issued result.

Before starting, the laboratory lead and clinical reviewer record the eligibility criteria, target sample size, rule for borderline findings, review period and acceptance limits. Copy the following table into the institution's study record and fill in the limits before examining outcomes.

| Measure | Unit or denominator | Site acceptance limit | Observed result and uncertainty |
| --- | --- | --- | --- |
| Missed urgent reviews | Missed alerts / all cases adjudicated as urgent | Pending | Pending |
| Misassociated reports | Reports with incorrect sample, partner or PCR run / reports checked | Pending | Pending |
| Screening agreement | Sensitivity and specificity by intended pattern with reference available | Pending | Pending |
| Image performance | Per-class count error, recall and mask overlap by pre-specified subgroup | Pending | Pending |
| Review effort | Paired difference in review time per case, corrections / reports reviewed | Pending | Pending |

For each paired case, record a study code, input channel, reference action, ThalLink action, issued report association check, time in each workflow, correction required, reason and adjudicated outcome. For imaging, include the image export's model hash and threshold. Record the start and end of each review using the same definition for both workflows. Store case-level records with the institution and publish only approved aggregate results.

The review team records a decision for each module against its pre-specified limits, unresolved discrepancies, intended scope, owner and decision date. Where evidence is incomplete or a limit is missed, document the necessary change and evaluate the revised version on independent cases.

For method-specific laboratory review in Thailand, consult the [Department of Medical Sciences laboratory handbook (2567)](https://www.neoscreen.go.th/images/pdf/Thalasemia_2567.pdf). For reporting an AI diagnostic accuracy study, see [STARD-AI](https://www.nature.com/articles/s41591-025-03953-8).

## Sign-off record

Before any claim of clinical readiness, record the evaluated software version, data provenance and approval, case counts, subgroup coverage, reference standards, pre-specified acceptance criteria, results with uncertainty, unresolved limitations, reviewers, and approval date. Until that work is completed, describe the application as an unvalidated research prototype for supervised review.
