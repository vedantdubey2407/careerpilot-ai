"""Recorded-shape provider responses for contract tests.

Field names and structure follow each provider's public documentation (see docs/API_DOCUMENTATION.md,
"Job sources"). Content (companies, titles, URLs) is invented for tests and isn't real data.
"""

from __future__ import annotations

REMOTIVE = {
    "0-legal-notice": "Remotive API Legal Notice",
    "job-count": 2,
    "jobs": [
        {
            "id": 1900001,
            "url": "https://remotive.com/remote-jobs/software-dev/backend-engineer-1900001",
            "title": "Backend Engineer (Python)",
            "company_name": "Testwave Analytics",
            "company_logo": "https://remotive.com/job/1900001/logo",
            "category": "Software Development",
            "tags": ["python", "django", "aws"],
            "job_type": "full_time",
            "publication_date": "2026-11-28T10:23:26",
            "candidate_required_location": "India",
            "salary": "$40,000 - $55,000",
            "description": "<p>We build analytics APIs.</p><h3>Requirements</h3><ul><li>3+ years of experience "
            "with Python</li><li>PostgreSQL</li></ul><h3>Nice to have</h3><ul><li>Kubernetes</li></ul>",
        },
        {
            "id": 1900002,
            "url": "https://remotive.com/remote-jobs/data/data-intern-1900002",
            "title": "Data Analyst Intern",
            "company_name": "Testwave Analytics",
            "category": "Data",
            "tags": [],
            "job_type": "internship",
            "publication_date": "2026-11-30T08:00:00",
            "candidate_required_location": "Worldwide",
            "salary": "",
            "description": "<p>Help us analyse product usage with SQL and Excel.</p>",
        },
    ],
}

ARBEITNOW_PAGE_1 = {
    "data": [
        {
            "slug": "ml-engineer-testlab-berlin-101",
            "company_name": "Testlab GmbH",
            "title": "Machine Learning Engineer (m/f/d)",
            "description": "<p>Requirements:</p><ul><li>PyTorch</li><li>Python</li></ul>",
            "remote": False,
            "url": "https://www.arbeitnow.com/jobs/companies/testlab/ml-engineer-testlab-berlin-101",
            "tags": ["Machine Learning", "Python"],
            "job_types": ["Full time"],
            "location": "Berlin",
            "created_at": 1764500000,
        }
    ],
    "links": {
        "first": "https://www.arbeitnow.com/api/job-board-api?page=1",
        "next": "https://www.arbeitnow.com/api/job-board-api?page=2",
    },
    "meta": {"current_page": 1},
}
ARBEITNOW_PAGE_2 = {
    "data": [
        {
            "slug": "werkstudent-backend-testlab-102",
            "company_name": "Testlab GmbH",
            "title": "Werkstudent Backend Development",
            "description": "<p>Work with Node.js and MongoDB.</p>",
            "remote": True,
            "url": "https://www.arbeitnow.com/jobs/companies/testlab/werkstudent-backend-testlab-102",
            "tags": ["Node.js"],
            "job_types": ["Part time"],
            "location": "Remote",
            "created_at": 1764600000,
        }
    ],
    "links": {"next": None},
    "meta": {"current_page": 2},
}

GREENHOUSE = {
    "jobs": [
        {
            "id": 7001,
            "internal_job_id": 9001,
            "title": "Software Engineer, Platform",
            "updated_at": "2026-11-20T10:55:28-05:00",
            "requisition_id": "50",
            "location": {"name": "Bengaluru, Karnataka, India"},
            "absolute_url": "https://boards.greenhouse.io/testcorp/jobs/7001",
            "metadata": None,
            # Greenhouse HTML-escapes content
            "content": "&lt;p&gt;Hybrid role in our Bengaluru office.&lt;/p&gt;&lt;h3&gt;What you&amp;#39;ll need"
            "&lt;/h3&gt;&lt;ul&gt;&lt;li&gt;Go or Java&lt;/li&gt;&lt;li&gt;Kubernetes&lt;/li&gt;&lt;/ul&gt;",
            "departments": [{"id": 1, "name": "Engineering", "parent_id": None, "child_ids": []}],
            "offices": [
                {"id": 2, "name": "Bengaluru", "location": "Bengaluru, India", "parent_id": None, "child_ids": []}
            ],
        }
    ],
    "meta": {"total": 1},
}

LEVER = [
    {
        "id": "5ac21346-8e0c-4494-8e7a-000000000001",
        "text": "Frontend Engineer",
        "hostedUrl": "https://jobs.lever.co/testsite/5ac21346-8e0c-4494-8e7a-000000000001",
        "applyUrl": "https://jobs.lever.co/testsite/5ac21346-8e0c-4494-8e7a-000000000001/apply",
        "categories": {
            "commitment": "Full-time",
            "department": "Engineering",
            "location": "Remote - India",
            "team": "Web",
            "allLocations": ["Remote - India"],
        },
        "createdAt": 1764000000000,
        "description": "<div>Build our React and TypeScript web app.</div>",
        "descriptionPlain": "Build our React and TypeScript web app.",
        "lists": [
            {"text": "Requirements", "content": "<li>React</li><li>TypeScript</li>"},
            {"text": "Nice to have", "content": "<li>Next.js</li>"},
        ],
        "additional": "",
        "workplaceType": "remote",
        "salaryRange": {"min": 1800000, "max": 2600000, "currency": "INR", "interval": "per-year-salary"},
        "country": "IN",
    }
]

ADZUNA = {
    "count": 1,
    "results": [
        {
            "id": "4930000001",
            "title": "Python Developer",
            "description": "We are hiring a Python developer with Django and REST API experience to join our "
            "Bangalore team...",
            "redirect_url": "https://www.adzuna.in/details/4930000001",
            "created": "2026-11-29T09:00:00Z",
            "company": {"display_name": "Testcraft Solutions Pvt Ltd"},
            "location": {"display_name": "Bangalore, Karnataka", "area": ["India", "Karnataka", "Bangalore"]},
            "salary_min": 600000,
            "salary_max": 900000,
            "salary_is_predicted": "1",
            "contract_time": "full_time",
            "contract_type": "permanent",
            "category": {"label": "IT Jobs", "tag": "it-jobs"},
        }
    ],
}
