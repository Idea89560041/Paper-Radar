# Brain Image / Neuroimage Paper Radar

This repository powers a daily GitHub Pages dashboard for recent brain image, neuroimage, and high-value medical imaging papers.

Brain World Models is a dedicated topic covering AI models for brain-state prediction, brain activity simulation, neural dynamics, and fMRI or other neuroimaging time series.

Diffusion MRI Disease Diagnosis covers AI diagnosis, disease classification, and prognosis using dMRI, DTI, and related diffusion imaging. AD/dementia, amyloid/tau PET, and Parkinson/Lewy-body/FTD are no longer standalone topics or dedicated searches.

Only papers with explicit AI or machine-learning methods in their title or abstract are eligible, including papers from flagship journals. Traditional medical-mechanism studies, statistical normative models, and correlation-focused neuroscience papers are excluded. AI papers that use correlation as an evaluation metric remain eligible.

The radar prioritizes computational imaging and AI papers involving Brain image / Neuroimage data, including diffusion MRI disease diagnosis, diffusion MRI segmentation and parcellation, white-matter tract or bundle segmentation, MRI, fMRI, PET, medical imaging world models, foundation models, diagnosis, prognosis, and prediction. It also tracks brain-centered multi-organ longitudinal trajectories, brain-body / brain-organ axes, and whole-body or total-body PET/MRI.

The site is updated automatically every day at about 08:00 China/Hong Kong/Singapore time:

https://idea89560041.github.io/Paper-Radar/

For exploratory browsing, the GitHub Actions manual run can temporarily backfill recent years; the scheduled daily run uses a 180-day rolling window with sent-state deduplication.

It searches PubMed, Semantic Scholar, Crossref, and arXiv. Daily results focus on the journals listed in `config.yaml`, with up to three relevant conference papers and three preprints per digest. All results pass the same AI and topic filters and are deduplicated before publication.
