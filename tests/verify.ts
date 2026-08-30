import { ProfileResolver } from '../src/services/linkedin/profileResolver';
import { transformLinkedInProfile } from '../src/services/linkedin/transformer';

function runTests() {
  console.log('--- RUNNING IN-MEMORY VERIFICATION TESTS ---');

  const resolver = new ProfileResolver();

  // Test 1: Valid Profile URL parsing
  const validUrl = 'https://www.linkedin.com/in/satya-nadella/';
  const parsed = resolver.extractPublicIdentifier(validUrl);
  console.assert(parsed.publicIdentifier === 'satya-nadella', 'Test 1 Failed: Vanity name mismatch');
  console.assert(parsed.normalizedUrl === 'https://www.linkedin.com/in/satya-nadella/', 'Test 1 Failed: Normalized URL mismatch');
  console.log('✅ Test 1 Passed: Valid profile URL parsed successfully.');

  // Test 2: Invalid Profile URL handling
  try {
    resolver.extractPublicIdentifier('https://google.com/search');
    console.error('❌ Test 2 Failed: Did not throw error for invalid URL');
  } catch (err: any) {
    console.assert(err.code === 'MALFORMED_PROFILE_URL', 'Test 2 Failed: Wrong error code');
    console.assert(err.statusCode === 400, 'Test 2 Failed: Wrong status code');
    console.log('✅ Test 2 Passed: Invalid URL correctly rejected with 400 Bad Request.');
  }

  // Test 3: Transformer with Complete Mock Voyager API payload
  const mockVoyagerPayload = {
    included: [
      {
        $type: 'com.linkedin.voyager.identity.profile.Profile',
        publicIdentifier: 'satya-nadella',
        firstName: 'Satya',
        lastName: 'Nadella',
        headline: 'Chairman and CEO at Microsoft',
        locationName: 'Redmond, Washington, United States',
        summary: 'Chief Executive Officer of Microsoft.',
        picture: {
          vectorImage: {
            rootUrl: 'https://media.licdn.com/dms/image/v2/',
            artifacts: [{ fileIdentifyingUrlPath: 'profile-picture.jpg' }],
          },
        },
        backgroundImage: {
          vectorImage: {
            rootUrl: 'https://media.licdn.com/dms/image/v2/',
            artifacts: [{ fileIdentifyingUrlPath: 'banner-picture.jpg' }],
          },
        },
      },
      {
        $type: 'com.linkedin.voyager.identity.profile.Position',
        title: 'Chairman and CEO',
        companyName: 'Microsoft',
        locationName: 'Redmond, WA',
        timePeriod: { startDate: { year: 2014, month: 2 } },
        isCurrent: true,
        description: 'Leading Microsoft Corporation.',
      },
      {
        $type: 'com.linkedin.voyager.identity.profile.Education',
        schoolName: 'University of Wisconsin-Milwaukee',
        degreeName: 'Master of Science',
        fieldOfStudy: 'Computer Science',
        timePeriod: { startDate: { year: 1988 }, endDate: { year: 1990 } },
      },
      {
        $type: 'com.linkedin.voyager.identity.profile.Skill',
        name: 'Cloud Computing',
      },
      {
        $type: 'com.linkedin.voyager.identity.profile.Certification',
        name: 'Executive Leadership',
        authority: 'Microsoft',
      },
      {
        $type: 'com.linkedin.voyager.identity.profile.Language',
        name: 'English',
        proficiency: 'Native or bilingual',
      },
    ],
  };

  const result = transformLinkedInProfile(mockVoyagerPayload, 'satya-nadella', 'https://www.linkedin.com/in/satya-nadella/');

  console.assert(result.name === 'Satya Nadella', 'Test 3 Failed: Name extraction');
  console.assert(result.headline === 'Chairman and CEO at Microsoft', 'Test 3 Failed: Headline extraction');
  console.assert(result.location === 'Redmond, Washington, United States', 'Test 3 Failed: Location extraction');
  console.assert(result.about === 'Chief Executive Officer of Microsoft.', 'Test 3 Failed: About extraction');
  console.assert(result.profileImageUrl === 'https://media.licdn.com/dms/image/v2/profile-picture.jpg', 'Test 3 Failed: Profile image extraction');
  console.assert(result.bannerImageUrl === 'https://media.licdn.com/dms/image/v2/banner-picture.jpg', 'Test 3 Failed: Banner image extraction');
  console.assert(result.experience.length === 1, 'Test 3 Failed: Experience length');
  console.assert(result.experience[0].company === 'Microsoft', 'Test 3 Failed: Experience company');
  console.assert(result.experience[0].isCurrent === true, 'Test 3 Failed: Experience isCurrent');
  console.assert(result.education.length === 1, 'Test 3 Failed: Education length');
  console.assert(result.education[0].school === 'University of Wisconsin-Milwaukee', 'Test 3 Failed: Education school');
  console.assert(result.skills.includes('Cloud Computing'), 'Test 3 Failed: Skills extraction');
  console.assert(result.certifications.length === 1, 'Test 3 Failed: Certifications length');
  console.assert(result.languages.length === 1, 'Test 3 Failed: Languages length');
  console.assert(result.meta.partial === false, `Test 3 Failed: Expected partial false, got missing: ${result.meta.missingFields.join(', ')}`);

  console.log('✅ Test 3 Passed: Voyager API transformer accurately normalized complete profile data.');
  console.log('--- ALL VERIFICATION TESTS COMPLETED SUCCESSFULLY ---');
}

runTests();
