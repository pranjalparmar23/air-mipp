import type { InterviewOptions } from '../services/api'

/**
 * A small, real-shaped answer of GET /candidate/interview/options, for tests: three of
 * the families and three of the types, with the six levels. The wording is that of the
 * registries. Each call gives new objects, so a test may change what it gets.
 */
export function interviewOptions(change: Partial<InterviewOptions> = {}): InterviewOptions {
  return {
    families: [
      {
        id: 'software-engineering',
        label: 'Software engineering',
        track: 'technical',
        description:
          'Building, testing and running software, from web and mobile apps to infrastructure.',
        example_roles: ['Backend Engineer', 'Frontend Engineer', 'DevOps Engineer'],
      },
      {
        id: 'finance',
        label: 'Finance and accounting',
        track: 'non_technical',
        description: 'Managing money, reporting and risk for an organisation.',
        example_roles: ['Accountant', 'Financial Analyst', 'Auditor'],
      },
      {
        id: 'healthcare',
        label: 'Healthcare',
        track: 'non_technical',
        description: 'Caring for patients and supporting clinical and health services.',
        example_roles: ['Staff Nurse', 'Physician', 'Pharmacist'],
      },
    ],
    levels: [
      { id: 'intern', label: 'Intern or trainee', years_min: 0, years_max: 0 },
      { id: 'entry', label: 'Entry level (fresher)', years_min: 0, years_max: 2 },
      { id: 'mid', label: 'Mid level', years_min: 2, years_max: 5 },
      { id: 'senior', label: 'Senior', years_min: 5, years_max: 8 },
      { id: 'lead', label: 'Lead or staff', years_min: 8, years_max: 12 },
      { id: 'executive', label: 'Director or executive', years_min: 10, years_max: null },
    ],
    interview_types: [
      {
        id: 'technical',
        label: 'Technical interview',
        description: 'Questions about the knowledge and skills of the role.',
        delivery: 'conversation',
        focus: ['knowledge of the field', 'problem solving'],
        minutes: 30,
        questions: { minimum: 3, default: 6, maximum: 10 },
        recommended_families: ['software-engineering', 'finance', 'healthcare'],
        recommended_levels: ['intern', 'entry', 'mid', 'senior', 'lead', 'executive'],
      },
      {
        id: 'panel',
        label: 'Panel interview',
        description: 'Several interviewers question you together, each from their own angle.',
        delivery: 'panel',
        focus: ['consistent answers to different interviewers', 'composure'],
        minutes: 45,
        questions: { minimum: 4, default: 6, maximum: 10 },
        recommended_families: ['software-engineering', 'finance', 'healthcare'],
        recommended_levels: ['mid', 'senior', 'lead', 'executive'],
      },
      {
        id: 'campus-hr',
        label: 'Campus / fresher HR interview',
        description: 'The first HR round for a student or recent graduate.',
        delivery: 'conversation',
        focus: ['self introduction', 'studies and projects'],
        minutes: 20,
        questions: { minimum: 4, default: 6, maximum: 8 },
        recommended_families: ['software-engineering', 'finance'],
        recommended_levels: ['intern', 'entry'],
      },
    ],
    languages: [{ id: 'en', label: 'English' }],
    defaults: {
      role_family: 'general',
      role_family_label: 'General',
      level: 'mid',
      level_label: 'Mid level',
      interview_type: 'general',
      interview_type_label: 'Mixed mock interview',
      max_questions: 6,
      minutes: 30,
      language: 'en',
      voice: false,
    },
    ...change,
  }
}