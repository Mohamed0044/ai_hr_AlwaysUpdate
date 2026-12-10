import os
import json

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from core.flows.hr_pipline.flow import HrPipelineFlow


SAMPLE_RESUME = """
Jane Doe
Backend Engineer

Experience:
- 4 years building REST APIs with Python and Django.
- Designed PostgreSQL schemas and optimised queries.
- Worked with Docker and CI/CD pipelines.

Skills: Python, Django, PostgreSQL, Docker, Git, REST APIs.
Soft skills: clear communicator, mentors junior developers.
"""


def main():
    pipeline = HrPipelineFlow()

    result = pipeline.kickoff(
        inputs={
            "candidate_resume": SAMPLE_RESUME,
            "job_title": "Senior Backend Engineer",
            "job_description": (
                "Build and scale Django REST APIs backed by PostgreSQL, "
                "with strong testing and cloud deployment skills."
            ),
            "required_skills": "Python, Django, PostgreSQL, AWS, Testing",
        }
    )

    print("\nSCREENING REPORT")
    print(json.dumps(result.get("screening_report"), indent=2))

    print("\nINTERVIEW QUESTIONS")
    print(json.dumps(result.get("interview_questions"), indent=2))


if __name__ == "__main__":
    main()