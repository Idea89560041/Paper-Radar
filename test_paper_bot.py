import unittest
from unittest.mock import Mock, patch

import paper_bot as bot


class RetrievalTests(unittest.TestCase):
    def test_journal_cap_keeps_diversity_and_combines_abbreviations(self):
        cfg = bot.load_config("config.yaml")
        cfg["site"]["max_papers"] = 6
        venues = ["NeuroImage"] * 8 + ["Med Image Anal", "Medical Image Analysis"] * 3 + ["Radiology"]
        papers = [
            bot.Paper(source="PubMed", title=f"Brain MRI transformer {index}", authors=[],
                      abstract="", url=f"https://example.org/{index}", published_date="2026-12-14",
                      query="brain MRI", venue=venue, score=100 - index)
            for index, venue in enumerate(venues)
        ]
        selected = bot.select_diverse_papers(papers, cfg)
        self.assertEqual(len(selected), 6)
        self.assertEqual(sum(p.venue == "NeuroImage" for p in selected), 3)
        self.assertIn("Radiology", [p.venue for p in selected])
        self.assertEqual(len(bot.select_diverse_papers(papers[8:-1], cfg)), 3)

    def test_cv_catalogs_use_current_year_only(self):
        from cv_hotspots import current_conference_catalogs
        self.assertEqual([venue for venue, _ in current_conference_catalogs(2026)], ["CVPR 2026", "ECCV 2026"])
        self.assertEqual([venue for venue, _ in current_conference_catalogs(2027)], ["CVPR 2027", "ICCV 2027"])

    def test_cv_hotspots_are_capped_even_when_other_filters_relax(self):
        cfg = bot.load_config("config.yaml")
        cfg["site"].update(journals_only=False, allowed_venue_categories=["cv_hotspot"], max_cv_hotspots=5)
        papers = []
        for index in range(6):
            paper = bot.Paper(
                source="CVF Hot Ideas", title=f"Visual geometry transformer {index}", authors=[],
                abstract="A visual geometry model for natural images.",
                url=f"https://openaccess.thecvf.com/content/CVPR2026/html/Author_{index}_CVPR_2026_paper.html",
                published_date="2026-06-01", query="3D geometry", venue="CVPR 2026",
                cv_hotspot=True, popularity_evidence="OpenAlex citations=90: https://openalex.org/W123",
                citation_count=90,
            )
            self.assertGreaterEqual(bot.score_paper(paper, cfg).score, cfg["scoring"]["min_score"])
            papers.append(paper)
        self.assertEqual(len(bot.select_diverse_papers(papers, cfg)), 5)
        cfg["site"]["max_cv_hotspots"] = 0
        self.assertEqual(bot.select_diverse_papers(papers, cfg), [])
        papers[0].popularity_evidence = ""
        self.assertEqual(bot.score_paper(papers[0], cfg).reasons, ["unverified-cv-hotspot"])

    def test_official_cv_proceedings_parser(self):
        from cv_hotspots import ProceedingsParser, is_official_paper
        parser = ProceedingsParser()
        parser.feed('<meta name="citation_author" content="A. Researcher">'
                    '<a href="/content/CVPR2026/html/Author_CVPR_2026_paper.html">A <b>Visual</b> Model</a>'
                    '<div id="abstract">A transformer <i>method</i> for vision.</div>')
        self.assertEqual(parser.meta["citation_author"], ["A. Researcher"])
        self.assertIn("method", parser.abstract)
        self.assertEqual(parser.links[0][1], "A Visual Model")
        self.assertFalse(is_official_paper("https://example.org/content/CVPR2026/html/paper.html"))

    def test_cv_daily_limit_uses_existing_sent_state(self):
        from cv_hotspots import fetch_cv_hotspots
        cfg = bot.load_config("config.yaml")
        cfg["cv_hotspots"]["enabled"] = True
        cfg["site"]["max_cv_hotspots"] = 5
        now = bot.dt.datetime.now(bot.dt.timezone.utc).isoformat()
        state = {"sent_ids": {str(i): {"source": "CVF Hot Ideas",
                 "state_namespace": bot.state_namespace(cfg), "sent_at": now} for i in range(5)}}
        with patch.object(bot, "load_state", return_value=state), \
                patch.object(bot, "requests_get_text") as get:
            self.assertEqual(fetch_cv_hotspots(cfg), [])
            get.assert_not_called()
        self.assertEqual(cfg["_cv_remaining_today"], 0)

    def test_journal_digest_excludes_conferences_preprints_and_near_match_venues(self):
        cfg = bot.load_config("config.yaml")
        venues = ["Medical Image Analysis", "Nature Machine Intelligence", "NeuroImage",
                  "CVPR", "MICCAI", "arXiv", "Nature and Science of Sleep",
                  "Workshop on Radiology", "NeuroImage: Reports"]
        papers = [
            bot.Paper(source="Semantic Scholar", title=f"Brain MRI transformer paper {index}",
                      authors=[], abstract="", url=f"https://example.org/{index}",
                      published_date="2026-12-14", query="brain MRI", venue=venue)
            for index, venue in enumerate(venues)
        ]
        cfg["site"]["journals_only"] = True
        with patch.object(bot, "safe_fetch", side_effect=[[], [], [], [], papers, []]):
            selected = bot.fetch_score_sort_papers(cfg)
        self.assertEqual({paper.venue for paper in selected}, set(venues[:3]))

    def test_related_conferences_and_preprints_are_capped(self):
        cfg = bot.load_config("config.yaml")
        venues = ["Medical Image Analysis"] + ["2026 IEEE/CVF Conference on Computer Vision and Pattern Recognition"] * 4 + ["arXiv"] * 4
        papers = [
            bot.Paper(source="Semantic Scholar", title=f"Brain MRI segmentation with a transformer {index}",
                      authors=[], abstract="Brain MRI white matter segmentation.",
                      url=f"https://example.org/{index}", published_date="2026-12-14",
                      query="brain MRI", venue=venue)
            for index, venue in enumerate(venues)
        ]
        papers.append(bot.Paper(source="Semantic Scholar", title="Transformer for road traffic prediction",
                               authors=[], abstract="", url="https://example.org/traffic",
                               published_date="2026-12-14", query="brain MRI", venue="CVPR"))
        with patch.object(bot, "safe_fetch", side_effect=[[], [], [], [], papers, []]):
            qualified = bot.fetch_score_sort_papers(cfg)
        self.assertEqual(len(qualified), 9)
        selected = bot.select_diverse_papers(qualified, cfg)
        categories = [bot.classify_venue_category(paper, cfg) for paper in selected]
        self.assertEqual(categories.count("conference"), 3)
        self.assertEqual(categories.count("preprint"), 3)
        self.assertIn("top_imaging_ai", categories)

    def test_recent_visual_self_improvement_preprint_passes_without_mri(self):
        import time
        from cv_hotspots import fetch_community_papers

        cfg = bot.load_config("config.yaml")
        today = bot.dt.datetime.now(bot.dt.timezone(bot.dt.timedelta(hours=8))).date()
        paper = {"id": "2612.12345", "title": "Self-improving visual segmentation",
                 "summary": "A visual model learns from its own segmentation predictions.",
                 "publishedAt": today.isoformat(), "upvotes": 25}
        stale = dict(paper, id="2611.12345", publishedAt=(today - bot.dt.timedelta(days=20)).isoformat())
        with patch.object(bot, "requests_get_json", side_effect=[[{"paper": paper}, {"paper": stale}]] + [[]] * 13):
            results = fetch_community_papers(bot, cfg["cv_hotspots"], today, time.monotonic() + 5)
        self.assertEqual(len(results), 1)
        self.assertIn("preprint", results[0].venue)
        self.assertGreater(bot.score_paper(results[0], cfg).score, cfg["scoring"]["min_score"])

    def test_diffusion_mri_diagnosis_and_removed_disease_topics(self):
        cfg = bot.load_config("config.yaml")
        cases = [
            ("Deep learning diagnosis of Parkinson disease from diffusion MRI", "Brain DTI patient classification.", True),
            ("Alzheimer classification using diffusion tensor imaging", "A neural network uses brain white matter features.", True),
            ("Diffusion MRI tract segmentation with a transformer", "White matter bundle segmentation.", False),
            ("Diffusion model for brain MRI synthesis", "Deep learning image generation for disease imaging.", False),
            ("Alzheimer diagnosis with amyloid PET", "A transformer analyses brain PET.", False),
        ]
        removed = {"AD / Dementia Diagnosis", "Aβ / Amyloid / Tau PET", "Parkinson / Lewy Body / FTD"}
        self.assertFalse(removed.intersection(label for label, _ in bot.TOPIC_RULES))
        for title, abstract, expected in cases:
            with self.subTest(title=title):
                paper = bot.Paper(source="PubMed", title=title, authors=[], abstract=abstract,
                                  url="https://example.org/paper", published_date="2026-10-20",
                                  query="dMRI disease diagnosis", venue="Medical Image Analysis")
                scored = bot.score_paper(paper, cfg)
                self.assertGreaterEqual(scored.score, cfg["scoring"]["min_score"])
                self.assertEqual(bot.infer_topic(scored) == "Diffusion MRI Disease Diagnosis", expected)
                self.assertNotIn(bot.infer_topic(scored), removed)

    def test_brain_world_model_passes_ai_filter_and_has_own_topic(self):
        cfg = bot.load_config("config.yaml")
        paper = bot.Paper(source="arXiv", title="Brain world models for brain activity prediction",
                          authors=[], abstract="A neural world model learns brain dynamics from fMRI.",
                          url="https://example.org/brain-world-model", published_date="2026-10-20",
                          query="brain world model", venue="arXiv")
        scored = bot.score_paper(paper, cfg)
        self.assertGreaterEqual(scored.score, cfg["scoring"]["min_score"])
        self.assertEqual(bot.infer_topic(scored), "Brain World Models")
        paper.title = "Radiology world models for CT"
        paper.abstract = "A transformer predicts lung CT images."
        self.assertEqual(bot.infer_topic(paper), "Medical Imaging World Models")

    def test_correlation_focus_and_ai_evaluation_are_distinguished(self):
        cfg = bot.load_config("config.yaml")
        cases = [
            ("Correlations between brain MRI volume and inflammation", "Longitudinal regression and quantification.", "missing-ai-dl-method"),
            ("Associations of brain MRI with medical risk factors", "Machine learning was mentioned for future work.", "correlation-focused-neuroscience"),
            ("Transformer segmentation of diffusion MRI", "We evaluate predictions using correlation and Dice scores.", None),
        ]
        for title, abstract, rejection in cases:
            with self.subTest(title=title):
                paper = bot.Paper(source="PubMed", title=title, authors=[], abstract=abstract,
                                  url="https://example.org/paper", published_date="2026-10-01",
                                  query="deep learning", venue="Nature Communications")
                scored = bot.score_paper(paper, cfg)
                if rejection:
                    self.assertEqual(scored.reasons, [rejection])
                else:
                    self.assertGreaterEqual(scored.score, cfg["scoring"]["min_score"])

    def test_iscience_is_always_excluded(self):
        cfg = bot.load_config("config.yaml")
        paper = bot.Paper(
            source="PubMed",
            title="Deep learning segmentation of brain MRI",
            authors=[],
            abstract="A transformer segments neuroimaging data.",
            url="https://example.org/iscience-paper",
            published_date="2026-10-01",
            query="brain MRI deep learning",
            venue="iScience",
        )
        scored = bot.score_paper(paper, cfg)
        self.assertEqual(scored.score, -999.0)
        self.assertEqual(scored.reasons, ["hard-exclude-venue:iscience"])
        self.assertEqual(bot.classify_venue_category(paper, cfg), "other")
        configured_venues = (
            cfg["top_journal_families"]["pubmed_journals"]
            + cfg["top_journal_families"]["crossref_journals"]
            + cfg["venue_categories"]["flagship_subjournal"]
        )
        self.assertNotIn("iScience", configured_venues)

    def test_diffusion_mri_segmentation_topic_is_prioritized(self):
        cfg = bot.load_config("config.yaml")
        paper = bot.Paper(
            source="arXiv",
            title="Transformer-based diffusion MRI white matter tract segmentation",
            authors=[],
            abstract="We parcellate fiber bundles from dMRI tractography using deep learning.",
            url="https://arxiv.org/abs/2609.12345",
            published_date="2026-09-20",
            query="diffusion MRI segmentation parcellation",
            venue="arXiv",
        )
        scored = bot.score_paper(paper, cfg)
        self.assertGreaterEqual(scored.score, cfg["scoring"]["min_score"])
        self.assertEqual(bot.infer_topic(scored), "Diffusion MRI Segmentation / Parcellation")

    def test_new_topic_queries_fit_source_limits(self):
        cfg = bot.load_config("config.yaml")
        profile = cfg["research_profile"]
        self.assertLessEqual(
            len(profile["pubmed_queries"]) + len(bot.build_pubmed_top_journal_queries(cfg)),
            cfg["sources"]["pubmed"]["max_queries"],
        )
        self.assertLessEqual(len(profile["arxiv_queries"]), cfg["sources"]["arxiv"]["max_queries"])
        self.assertLessEqual(
            len(profile["semantic_scholar_queries"]),
            cfg["sources"]["semantic_scholar"]["max_queries"],
        )

    def test_flagship_brain_imaging_without_ai_terms_is_rejected(self):
        cfg = bot.load_config("config.yaml")
        cases = [
            bot.Paper(
                source="Crossref Top Journals",
                title="White matter micro- and macrostructure brain charts for the human lifespan",
                authors=[],
                abstract="By processing and standardizing 35,120 brain scans, we mapped white matter pathways across life.",
                url="https://doi.org/10.1038/s41586-026-10454-2",
                published_date="2026-05-13",
                query="flagship brain imaging",
                venue="Nature",
                doi="10.1038/s41586-026-10454-2",
            ),
            bot.Paper(
                source="PubMed",
                title="Lifespan normative modeling of brain microstructure",
                authors=[],
                abstract="A normative model based on diffusion MRI and DTI detects MCI and Alzheimer's disease deviations while accounting for scanning protocol parameters.",
                url="https://doi.org/10.1038/s41467-026-72875-x",
                published_date="2026-05-27",
                query="flagship brain imaging",
                venue="Nature Communications",
                doi="10.1038/s41467-026-72875-x",
            ),
        ]
        for paper in cases:
            scored = bot.score_paper(paper, cfg)
            self.assertEqual(scored.score, -999.0)
            self.assertEqual(scored.reasons, ["missing-ai-dl-method"])

    def test_non_flagship_neuroscience_without_ai_is_still_rejected(self):
        cfg = bot.load_config("config.yaml")
        paper = bot.Paper(
            source="PubMed",
            title="White matter brain charts across the lifespan",
            authors=[],
            abstract="Diffusion MRI measurements of normal brain development.",
            url="https://example.org/paper",
            published_date="2026-05-13",
            query="brain imaging",
            venue="Journal of General Neuroscience",
        )
        self.assertEqual(bot.score_paper(paper, cfg).reasons, ["missing-ai-dl-method"])

    def test_protocol_article_is_excluded_by_title(self):
        cfg = bot.load_config("config.yaml")
        paper = bot.Paper(
            source="PubMed",
            title="Protocol for deep learning analysis of brain MRI",
            authors=[],
            abstract="Brain MRI segmentation study.",
            url="https://example.org/protocol",
            published_date="2026-09-01",
            query="brain MRI",
            venue="Nature Communications",
        )
        self.assertEqual(bot.score_paper(paper, cfg).reasons, ["hard-exclude:protocol"])

    def test_top_journal_queries_include_broad_brain_imaging_safety_net(self):
        cfg = bot.load_config("config.yaml")
        queries = bot.build_pubmed_top_journal_queries(cfg)
        self.assertTrue(any('"brain scans"[Title/Abstract]' in query for query in queries))
        self.assertTrue(any('"normative modeling"[Title/Abstract]' in query for query in queries))

    def test_long_ncbi_query_uses_post_and_retries(self):
        limited = Mock(status_code=429, headers={"retry-after": "0"})
        success = Mock(status_code=200)
        success.json.return_value = {"esearchresult": {"idlist": ["123"]}}
        params = {"term": "brain " * 1000}
        with patch.object(bot.requests, "post", side_effect=[limited, success]) as post, \
                patch.object(bot.requests, "get") as get:
            result = bot.requests_get_json("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi", params=params)
        self.assertEqual(result["esearchresult"]["idlist"], ["123"])
        self.assertEqual(post.call_count, 2)
        self.assertEqual(post.call_args.kwargs["data"], params)
        get.assert_not_called()

    def test_pubmed_full_journal_name_survives_selection(self):
        cfg = bot.load_config("config.yaml")
        cfg["sources"]["pubmed"].update(max_queries=1, sleep_seconds=0)
        xml = '''<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>123</PMID>
        <Article><ArticleTitle>Deep learning for brain MRI</ArticleTitle>
        <Abstract><AbstractText>Brain MRI deep learning segmentation.</AbstractText></Abstract>
        <Journal><Title>Nature Machine Intelligence</Title><ISOAbbreviation>Nat Mach Intell</ISOAbbreviation></Journal>
        </Article></MedlineCitation></PubmedArticle></PubmedArticleSet>'''
        with patch.object(bot, "requests_get_json", return_value={"esearchresult": {"idlist": ["123"]}}), \
                patch.object(bot, "requests_get_text", return_value=xml):
            papers = bot.fetch_pubmed(cfg)
        self.assertEqual(papers[0].venue, "Nature Machine Intelligence")
        self.assertEqual(bot.classify_venue_category(papers[0], cfg), "flagship_subjournal")
        self.assertEqual(len(bot.select_diverse_papers(papers, cfg)), 1)

    def test_crossref_budget_covers_multiple_topics(self):
        cfg = {"sources": {"crossref_top_journals": {"max_calls": 3, "sleep_seconds": 0}},
               "top_journal_families": {"crossref_journals": ["Nature", "Science", "Cell"],
                                        "crossref_topic_queries": ["brain", "world model", "trajectory"]}}
        with patch.object(bot, "requests_get_json", return_value={"message": {"items": []}}) as get:
            bot.fetch_crossref_top_journals(cfg)
        self.assertEqual({call.kwargs["params"]["query.bibliographic"] for call in get.call_args_list},
                         {"brain", "world model", "trajectory"})

    def test_total_fetch_failure_does_not_look_like_success(self):
        with patch.object(bot, "safe_fetch", return_value=[]):
            with self.assertRaisesRegex(RuntimeError, "refusing to publish"):
                bot.fetch_score_sort_papers({})


if __name__ == "__main__":
    unittest.main()
