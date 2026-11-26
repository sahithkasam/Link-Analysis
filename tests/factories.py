from app.schemas import LLMOutput


def sample_output() -> LLMOutput:
    """Synthetic fixture only; never represented as real model output."""
    return LLMOutput.model_validate(
        {
            "brand": {
                "name": "Acme",
                "category": "Retail analytics",
                "summary": (
                    "Acme offers retail reporting. It provides inventory and sales dashboards."
                ),
            },
            "analysis": {
                "competitor_analysis": {
                    "brand_overview": "Retail reporting",
                    "category": "Analytics",
                    "main_products_services": ["Inventory reports"],
                    "competitors": [
                        {
                            "name": name,
                            "website": None,
                            "main_service": "Retail reporting software",
                            "target_market": "Small retailers",
                            "strengths": ["Potential reporting overlap; verify"],
                            "gaps": ["Not verified"],
                            "source": "ai_suggestion",
                            "source_url": None,
                            "confidence": "low",
                        }
                        for name in ("Example A", "Example B", "Example C")
                    ],
                    "strengths": ["Inventory reporting"],
                    "opportunities": ["Publish dashboard examples"],
                    "verification_note": "Verify suggestions",
                },
                "top_search_queries": [
                    {
                        "query": f"retail inventory reports {index}",
                        "platforms": [platform],
                        "search_intent": "commercial",
                        "business_relevance": "Inventory reporting",
                        "target_audience": "Retail teams",
                    }
                    for index, platform in enumerate(
                        ("Google", "Facebook", "Instagram", "LinkedIn", "X")
                    )
                ],
                "search_volume_note": "No keyword API used",
                "seo_improvements": {
                    "primary_keywords": ["retail analytics"],
                    "secondary_keywords": ["inventory reports"],
                    "long_tail_keywords": ["inventory analytics for retail teams"],
                    "recommended_title": "Retail Analytics | Acme",
                    "meta_description": "Inventory and sales reporting for retail teams.",
                    "content_ideas": {
                        "landing_pages": ["Inventory reporting"],
                        "faqs": ["How do exports work?"],
                        "blog_topics": ["Tracking stock shortages"],
                        "location_pages": [],
                    },
                },
                "top_services": [
                    {
                        "name": name,
                        "description": "Retail reporting capability",
                        "target_industry": "Retail",
                        "target_customer": "Shop owners",
                        "main_benefit": "Understand sales",
                        "source": "site_content",
                    }
                    for name in (
                        "Inventory",
                        "Sales",
                        "Customers",
                        "Exports",
                        "Collaboration",
                    )
                ],
                "target_audience": {
                    "primary_audience": ["Retail teams"],
                    "secondary_audience": ["Shop owners"],
                    "industry_segments": ["Retail"],
                    "business_types": ["Shops"],
                    "customer_profiles": ["Inventory managers"],
                    "geographic_focus": None,
                    "needs_challenges": ["Stock shortages"],
                    "interests": ["Sales trends"],
                    "recommended_marketing_segments": ["Retail operations"],
                },
            },
        }
    )
