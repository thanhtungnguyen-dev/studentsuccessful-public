import { describe, expect, it } from "vitest";
import { briefTags, durationTag, payTag, termTag } from "./briefTags";

describe("brief job tags", () => {
  it("reads hourly and yearly pay only when the unit is clear", () => {
    expect(payTag("Pay: $32 - $38 per hour")).toBe("$32–$38/hr");
    expect(payTag("100,810.00 CAD Annually")).toBeNull(); // no dollar sign: not claimed
    expect(payTag("Salary $100,810.00 CAD Annually")).toBe("$101k/yr");
    expect(payTag("$25/hr")).toBe("$25/hr");
    expect(payTag("$75k-$90k a year")).toBe("$75k–$90k/yr");
    expect(payTag("A $500 relocation bonus")).toBeNull();
    expect(payTag("No pay listed")).toBeNull();
    expect(payTag("Get a $100 gift card for referrals")).toBeNull();
  });

  it("reads a real HPE posting: salary line after a long description", () => {
    const hpe = `We invest in your career.
Job Level: N/A
"The expected salary/wage range for this position is provided below.
– Canada: Hourly Salary CAD $17.95 - $31.00
The listed salary range reflects base salary.`;
    expect(payTag(hpe)).toBe("$17.95–$31/hr");
    const tags = briefTags({
      title: "Software Development Intern, AI-Assisted Development (Winter 2027) / Stagiaire (Hiver 2027)",
      description: `This role has been designed as 'Hybrid'.
${hpe}`,
      employment_type: "INTERNSHIP", work_mode: "HYBRID", role_name: "Software Engineer",
    });
    expect(tags.map((t) => t.label)).toEqual(["$17.95–$31/hr", "Winter 2027", "Internship", "Hybrid", "Software Engineer"]);
  });

  it("finds the work term in the title first", () => {
    expect(termTag("Software Developer Co-op (Winter 2027)", "Starts May 2027")).toBe("Winter 2027");
    expect(termTag("Software Intern", "Start date: january 2027")).toBe("January 2027");
    expect(termTag("Software Intern", "")).toBeNull();
  });

  it("shortens durations", () => {
    expect(durationTag("3-4 month or 12-16 month")).toBe("3–4 mo");
    expect(durationTag("a 12 month co-op")).toBe("12 mo");
    expect(durationTag("2027 months")).toBeNull();
  });

  it("builds a short ordered list", () => {
    const tags = briefTags({
      title: "Software Engineering Intern (Summer 2027)",
      description: "Earn $30/hr over 4 months.",
      employment_type: "INTERNSHIP",
      work_mode: "HYBRID",
      role_name: "Software Engineer",
    });
    expect(tags.map((t) => t.label)).toEqual(["$30/hr", "Summer 2027", "4 mo", "Internship", "Hybrid", "Software Engineer"]);
  });
});
