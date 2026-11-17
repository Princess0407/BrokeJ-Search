from __future__ import annotations

import hashlib
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from brokej_search.database.models import (
    Candidate,
    EntityStatement,
    Job,
    JobRequirement,
    ProfileEntity,
    ProfileSkill,
    SkillCatalog,
)
from brokej_search.evaluation.requirements import RequirementDecomposer
from brokej_search.evaluation.schemas import RequirementSource
from brokej_search.evaluation.service import _STRENGTH

from .schemas import (
    RequirementCoverage,
    SelectedEntity,
    SelectedSkill,
    TailoringPlan,
)

ENGINE_VERSION = "tailoring-v1"

# strength thresholds for coverage classification
_SATISFIED = 0.8
_PARTIAL = 0.4

# max projects to include (keep resume focused)
_MAX_PROJECTS = 4


class TailoringEngine:
    """Selects and ranks candidate content for a specific job.

    Only selects/filters existing profile data — never invents content.
    """

    def __init__(self) -> None:
        self._decomposer = RequirementDecomposer()

    def build_plan(self, session: Session, candidate_id: str, job_id: str) -> TailoringPlan:
        candidate = session.get(Candidate, candidate_id)
        job = session.get(Job, job_id)
        if not candidate or not candidate.current_profile_version_id:
            raise ValueError(f"No profile for candidate {candidate_id}")
        if not job:
            raise ValueError(f"Job {job_id} not found")

        pv_id = candidate.current_profile_version_id
        requirements = self._load_or_decompose_requirements(session, job)

        # Load all profile entities for this version
        entities = list(
            session.scalars(select(ProfileEntity).where(ProfileEntity.profile_version_id == pv_id))
        )

        # Load all profile skills with their catalog entries
        skills = list(
            session.scalars(
                select(ProfileSkill)
                .join(SkillCatalog)
                .where(ProfileSkill.profile_version_id == pv_id)
            )
        )

        # Build a set of required skill names (normalized)
        required_names = {
            (r.normalized_competency or r.original_text).casefold() for r in requirements
        }

        # Score every entity by relevance to job requirements
        entity_scores: dict[str, float] = {}
        entity_req_support: dict[str, list[str]] = {}
        for entity in entities:
            score, req_ids = self._score_entity(session, entity, requirements, required_names)
            entity_scores[entity.id] = score
            entity_req_support[entity.id] = req_ids

        # Partition and select entities
        experiences = sorted(
            [e for e in entities if e.entity_type == "experience"],
            key=lambda e: (-entity_scores[e.id], e.display_order),
        )
        projects = sorted(
            [e for e in entities if e.entity_type == "project"],
            key=lambda e: (-entity_scores[e.id], e.display_order),
        )
        education = sorted(
            [e for e in entities if e.entity_type == "education"],
            key=lambda e: (e.display_order,),
        )
        contributions = sorted(
            [e for e in entities if e.entity_type == "contribution"],
            key=lambda e: (-entity_scores[e.id], e.display_order),
        )
        achievements = sorted(
            [e for e in entities if e.entity_type == "achievement"],
            key=lambda e: (e.display_order,),
        )

        selected_exp = [
            self._select_entity(session, e, entity_scores[e.id], entity_req_support[e.id])
            for e in experiences
        ]
        selected_proj = [
            self._select_entity(session, e, entity_scores[e.id], entity_req_support[e.id])
            for e in projects[:_MAX_PROJECTS]
        ]
        selected_edu = [
            self._select_entity(session, e, entity_scores[e.id], entity_req_support[e.id])
            for e in education
        ]
        selected_oss = [
            self._select_entity(session, e, entity_scores[e.id], entity_req_support[e.id])
            for e in contributions
        ]
        selected_ach = [
            self._select_entity(session, e, entity_scores[e.id], entity_req_support[e.id])
            for e in achievements
        ]

        # Build skill list — only skills with evidence classification
        selected_skills = self._select_skills(session, skills, required_names)

        # Build requirement coverage
        all_entity_ids_included = (
            {e.entity_id for e in selected_exp}
            | {e.entity_id for e in selected_proj}
            | {e.entity_id for e in selected_edu}
            | {e.entity_id for e in selected_oss}
            | {e.entity_id for e in selected_ach}
        )
        coverage, missing, unsupported = self._coverage(
            requirements, entity_req_support, all_entity_ids_included, skills, required_names
        )

        # Objective summary: use existing professional_summary if available
        from brokej_search.database.models import CandidateDetail

        detail = session.scalar(
            select(CandidateDetail).where(CandidateDetail.profile_version_id == pv_id)
        )
        summary = detail.professional_summary if detail else None

        return TailoringPlan(
            candidate_id=candidate_id,
            job_id=job_id,
            profile_version_id=pv_id,
            engine_version=ENGINE_VERSION,
            selected_experiences=selected_exp,
            selected_projects=selected_proj,
            selected_education=selected_edu,
            selected_skills=selected_skills,
            selected_open_source=selected_oss,
            selected_achievements=selected_ach,
            objective_summary=summary,
            requirements_addressed=coverage,
            requirements_missing=missing,
            requirements_unsupported=unsupported,
        )

    def _load_or_decompose_requirements(self, session: Session, job: Job) -> list[JobRequirement]:
        source = RequirementSource(
            description=job.description_text or "",
            required_skills=job.required_skills,
            preferred_skills=job.preferred_skills,
            experience_requirements=job.experience_requirements,
            education_requirements=job.education_requirements,
            graduation_year_restrictions=job.graduation_year_restrictions,
        )
        source_hash = hashlib.sha256(
            json.dumps(source.model_dump(mode="json"), sort_keys=True).encode()
        ).hexdigest()[:16]

        existing = list(
            session.scalars(
                select(JobRequirement).where(
                    JobRequirement.job_id == job.id,
                    JobRequirement.source_hash == source_hash,
                )
            )
        )
        if existing:
            return existing

        schemas = self._decomposer.decompose(source)
        rows = []
        for s in schemas:
            row = JobRequirement(
                job_id=job.id,
                source_hash=source_hash,
                requirement_key=s.id,
                original_text=s.original_text,
                normalized_competency=s.normalized_competency,
                category=s.category,
                criticality=s.criticality,
                mandatory_status=s.mandatory_status,
                evidence_expected=s.evidence_expected,
                extraction_confidence=s.extraction_confidence,
                source_reference=s.source_reference,
                extractor_version=self._decomposer.version,
            )
            session.add(row)
            rows.append(row)
        session.flush()
        return rows

    def _score_entity(
        self,
        session: Session,
        entity: ProfileEntity,
        requirements: list[JobRequirement],
        required_names: set[str],
    ) -> tuple[float, list[str]]:
        """Return (relevance_score 0-1, list of requirement IDs this entity supports)."""
        # Collect skill names associated with this entity via evidence edges
        from brokej_search.database.models import EvidenceEdge

        edge_skills: dict[str, str] = {}  # skill_name → classification
        for edge in session.scalars(
            select(EvidenceEdge).where(EvidenceEdge.entity_id == entity.id)
        ):
            skill = session.scalar(
                select(SkillCatalog)
                .join(ProfileSkill, ProfileSkill.skill_id == SkillCatalog.id)
                .where(ProfileSkill.id == edge.profile_skill_id)
            )
            if skill:
                name = skill.canonical_name.casefold()
                # keep strongest classification
                if name not in edge_skills or _STRENGTH.get(edge.classification, 0) > _STRENGTH.get(
                    edge_skills[name], 0
                ):
                    edge_skills[name] = edge.classification

        # Collect statement text for keyword matching
        statement_text = " ".join(
            s.text.casefold()
            for s in session.scalars(
                select(EntityStatement).where(EntityStatement.entity_id == entity.id)
            )
        )

        matched_req_ids: list[str] = []
        total_strength = 0.0
        for req in requirements:
            competency = (req.normalized_competency or req.original_text).casefold()
            # skill match
            if competency in edge_skills:
                strength = _STRENGTH.get(edge_skills[competency], 0.0)
            else:
                # keyword match in statements (weaker)
                strength = 0.3 if competency in statement_text else 0.0
            if strength > 0:
                matched_req_ids.append(req.requirement_key)
                total_strength += strength

        if not requirements:
            return 0.0, []

        score = min(1.0, total_strength / len(requirements))
        return score, matched_req_ids

    def _select_entity(
        self,
        session: Session,
        entity: ProfileEntity,
        score: float,
        req_ids: list[str],
    ) -> SelectedEntity:
        # Always include all statements verbatim — we never modify or invent
        statements = [
            s.text
            for s in sorted(
                session.scalars(
                    select(EntityStatement).where(EntityStatement.entity_id == entity.id)
                ),
                key=lambda s: s.ordinal,
            )
        ]
        return SelectedEntity(
            entity_id=entity.id,
            entity_type=entity.entity_type,
            display_order=entity.display_order,
            statements=statements,
            relevance_score=score,
            supporting_requirements=req_ids,
            metadata=self._load_entity_metadata(session, entity),
        )

    def _load_entity_metadata(self, session: Session, entity: ProfileEntity) -> dict:
        from brokej_search.database.models import (
            Achievement,
            Contribution,
            Education,
            Experience,
            Project,
        )

        etype = entity.entity_type
        if etype == "experience":
            exp = session.get(Experience, entity.id)
            if exp:
                return {
                    "organization": exp.organization,
                    "role": exp.role,
                    "location": exp.location,
                    "work_arrangement": exp.work_arrangement,
                    "start_date": exp.start_date.isoformat() if exp.start_date else None,
                    "end_date": exp.end_date.isoformat() if exp.end_date else None,
                    "employment_type": exp.employment_type,
                }
        elif etype == "project":
            proj = session.get(Project, entity.id)
            if proj:
                return {
                    "name": proj.name,
                    "short_description": proj.short_description,
                    "repository_url": proj.repository_url,
                }
        elif etype == "education":
            edu = session.get(Education, entity.id)
            if edu:
                return {
                    "institution": edu.institution,
                    "degree": edu.degree,
                    "discipline": edu.discipline,
                    "location": edu.location,
                    "start_date": edu.start_date.isoformat() if edu.start_date else None,
                    "end_date": edu.end_date.isoformat() if edu.end_date else None,
                    "expected_graduation": edu.expected_graduation,
                }
        elif etype == "contribution":
            contrib = session.get(Contribution, entity.id)
            if contrib:
                return {
                    "repository": contrib.repository,
                    "reference": contrib.reference,
                    "contribution_type": contrib.contribution_type,
                    "evidence_url": contrib.evidence_url,
                    "status": contrib.status,
                }
        elif etype == "achievement":
            ach = session.get(Achievement, entity.id)
            if ach:
                return {
                    "name": ach.name,
                    "organization": ach.organization,
                    "achieved_year": ach.achieved_year,
                    "description": ach.description,
                }
        return {}

    def _select_skills(
        self,
        session: Session,
        skills: list[ProfileSkill],
        required_names: set[str],
    ) -> list[SelectedSkill]:
        result: list[SelectedSkill] = []
        for skill in skills:
            name = skill.catalog.canonical_name
            best_class = "unverified"
            entity_ids: list[str] = []
            for edge in skill.evidence:
                if _STRENGTH.get(edge.classification, 0) > _STRENGTH.get(best_class, 0):
                    best_class = edge.classification
                entity_ids.append(edge.entity_id)
            result.append(
                SelectedSkill(
                    skill_name=name,
                    evidence_classification=best_class,
                    verification_status=skill.verification_status,
                    supporting_entity_ids=list(dict.fromkeys(entity_ids)),
                    category=skill.catalog.category,
                )
            )
        # Sort: required/direct first, then alphabetical
        result.sort(
            key=lambda s: (
                0 if s.skill_name.casefold() in required_names else 1,
                -_STRENGTH.get(s.evidence_classification, 0),
                s.skill_name,
            )
        )
        return result

    def _coverage(
        self,
        requirements: list[JobRequirement],
        entity_req_support: dict[str, list[str]],
        included_entity_ids: set[str],
        skills: list[ProfileSkill],
        required_names: set[str],
    ) -> tuple[list[RequirementCoverage], list[str], list[str]]:
        # Invert: for each requirement, which included entities support it?
        req_to_entities: dict[str, list[str]] = {}
        for eid, req_ids in entity_req_support.items():
            if eid not in included_entity_ids:
                continue
            for rid in req_ids:
                req_to_entities.setdefault(rid, []).append(eid)

        skill_names = {s.catalog.canonical_name.casefold() for s in skills}

        coverage: list[RequirementCoverage] = []
        missing: list[str] = []
        unsupported: list[str] = []

        for req in requirements:
            rkey = req.requirement_key
            competency = (req.normalized_competency or req.original_text).casefold()
            supporting = req_to_entities.get(rkey, [])

            if supporting:
                # determine best classification from entity scores
                status = "satisfied"
                classification = "direct"
                coverage.append(
                    RequirementCoverage(
                        requirement_id=rkey,
                        requirement_text=req.original_text,
                        coverage_status=status,
                        supporting_entity_ids=supporting,
                        evidence_classification=classification,
                    )
                )
            elif competency in skill_names:
                # skill listed but no entity evidence → unsupported (candidate self-report)
                unsupported.append(req.original_text)
                coverage.append(
                    RequirementCoverage(
                        requirement_id=rkey,
                        requirement_text=req.original_text,
                        coverage_status="unsupported",
                        supporting_entity_ids=[],
                        evidence_classification="unverified",
                    )
                )
            else:
                missing.append(req.original_text)
                coverage.append(
                    RequirementCoverage(
                        requirement_id=rkey,
                        requirement_text=req.original_text,
                        coverage_status="missing",
                        supporting_entity_ids=[],
                        evidence_classification="unknown",
                    )
                )

        return coverage, missing, unsupported
