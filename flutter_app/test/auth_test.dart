import 'package:flutter_3_project/app.dart';
import 'package:flutter_3_project/data/auth/auth_repository.dart';
import 'package:flutter_3_project/data/auth/password_hasher.dart';
import 'package:flutter_3_project/data/auth/password_policy.dart';
import 'package:flutter_3_project/data/auth/secure_store.dart';
import 'package:flutter_3_project/views/common/cs_button.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

const strong = 'Pulse-Check-2026!';

void main() {
  group('password policy', () {
    test('rejects short, simple, common and personal passwords', () {
      expect(PasswordPolicy.evaluate('short1!A').isValid, isFalse);
      expect(PasswordPolicy.evaluate('alllowercase123!').isValid, isFalse);
      expect(PasswordPolicy.evaluate('Password123!').isValid, isFalse);
      expect(PasswordPolicy.evaluate('Ayesha-Secure-77', name: 'Ayesha Khan').isValid, isFalse);
      expect(PasswordPolicy.evaluate('Jordan.Smith#2026', email: 'jordan.smith@x.com').isValid, isFalse);
    });

    test('accepts a strong password and scores it', () {
      final check = PasswordPolicy.evaluate(strong, email: 'a@b.co', name: 'Sam Lee');
      expect(check.isValid, isTrue);
      expect(check.score, 4);
    });

    test('validates email addresses', () {
      expect(PasswordPolicy.isValidEmail('user@example.com'), isTrue);
      expect(PasswordPolicy.isValidEmail('user@'), isFalse);
      expect(PasswordPolicy.isValidEmail('not an email'), isFalse);
    });
  });

  group('password hasher', () {
    test('salts every hash and verifies only the right password', () async {
      final hasher = PasswordHasher(iterations: 1000);
      final a = await hasher.hash(strong);
      final b = await hasher.hash(strong);
      expect(a.salt, isNot(equals(b.salt)));
      expect(a.hash, isNot(equals(b.hash)));
      expect(a.hash.length, 64);
      expect(await hasher.verify(strong, a), isTrue);
      expect(await hasher.verify('Pulse-Check-2027!', a), isFalse);
      final round = PasswordHash.fromJson(a.toJson());
      expect(await hasher.verify(strong, round), isTrue);
    });

    test('constant-time compare', () {
      expect(PasswordHasher.constantTimeEquals([1, 2, 3], [1, 2, 3]), isTrue);
      expect(PasswordHasher.constantTimeEquals([1, 2, 3], [1, 2, 4]), isFalse);
      expect(PasswordHasher.constantTimeEquals([1, 2], [1, 2, 3]), isFalse);
    });

    test('default cost follows OWASP for PBKDF2-HMAC-SHA512', () {
      expect(PasswordHasher.defaultIterations, greaterThanOrEqualTo(210000));
    });
  });

  group('auth repository', () {
    late MemorySecureStore store;
    late DateTime now;
    late AuthRepository repo;

    setUp(() {
      store = MemorySecureStore();
      now = DateTime(2026, 11, 11, 9);
      repo = AuthRepository(store: store, hasher: PasswordHasher(iterations: 1000), now: () => now);
    });

    test('sign up stores a hash, never the password, and starts a session', () async {
      final r = await repo.signUp(name: 'Sam Lee', email: ' Sam@Example.com ', password: strong);
      expect(r, isA<AuthSuccess>());
      expect((r as AuthSuccess).user.email, 'sam@example.com');
      expect(store.values[AuthRepository.usersKey], isNot(contains(strong)));
      expect(store.values[AuthRepository.usersKey], contains('pbkdf2-hmac-sha512'));
      expect((await repo.currentUser())?.name, 'Sam Lee');
    });

    test('rejects weak passwords and duplicate emails', () async {
      expect(await repo.signUp(name: 'Sam', email: 'sam@example.com', password: 'weak'), isA<AuthFailure>());
      await repo.signUp(name: 'Sam', email: 'sam@example.com', password: strong);
      final dup = await repo.signUp(name: 'Sam', email: 'SAM@example.com', password: strong);
      expect(dup, isA<AuthFailure>());
    });

    test('sign in, sign out and generic errors', () async {
      await repo.signUp(name: 'Sam', email: 'sam@example.com', password: strong);
      await repo.signOut();
      expect(await repo.currentUser(), isNull);

      final unknown = await repo.signIn(email: 'nobody@example.com', password: strong) as AuthFailure;
      expect(unknown.message, AuthRepository.wrongCredentials);
      final wrong = await repo.signIn(email: 'sam@example.com', password: 'Wrong-Pass-2026!') as AuthFailure;
      expect(wrong.message, startsWith(AuthRepository.wrongCredentials));

      expect(await repo.signIn(email: 'sam@example.com', password: strong), isA<AuthSuccess>());
      expect(await repo.currentUser(), isNotNull);
    });

    test('locks the account after five wrong passwords', () async {
      await repo.signUp(name: 'Sam', email: 'sam@example.com', password: strong);
      AuthFailure? last;
      for (var i = 0; i < 5; i++) {
        last = await repo.signIn(email: 'sam@example.com', password: 'Wrong-Pass-2026!') as AuthFailure;
      }
      expect(last!.lockedUntil, now.add(const Duration(minutes: 5)));
      final blocked = await repo.signIn(email: 'sam@example.com', password: strong);
      expect(blocked, isA<AuthFailure>());
      now = now.add(const Duration(minutes: 6));
      expect(await repo.signIn(email: 'sam@example.com', password: strong), isA<AuthSuccess>());
    });

    test('sessions expire after seven days', () async {
      await repo.signUp(name: 'Sam', email: 'sam@example.com', password: strong);
      now = now.add(const Duration(days: 8));
      expect(await repo.currentUser(), isNull);
    });

    test('change password needs the current one and a new strong one', () async {
      await repo.signUp(name: 'Sam', email: 'sam@example.com', password: strong);
      expect(
        await repo.changePassword(email: 'sam@example.com', currentPassword: 'nope', newPassword: 'New-Pulse-2027!'),
        isA<AuthFailure>(),
      );
      expect(
        await repo.changePassword(email: 'sam@example.com', currentPassword: strong, newPassword: strong),
        isA<AuthFailure>(),
      );
      expect(
        await repo.changePassword(email: 'sam@example.com', currentPassword: strong, newPassword: 'New-Pulse-2027!'),
        isA<AuthSuccess>(),
      );
      await repo.signOut();
      expect(await repo.signIn(email: 'sam@example.com', password: 'New-Pulse-2027!'), isA<AuthSuccess>());
    });
  });

  group('login screen', () {
    Future<void> pumpLogin(WidgetTester tester, Size size) async {
      tester.view.physicalSize = size * 3;
      tester.view.devicePixelRatio = 3;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(BioSentinelApp(authRepository: AuthRepository(store: MemorySecureStore())));
      await tester.pump(const Duration(milliseconds: 500));
    }

    testWidgets('shows sign in when signed out, without overflow on small phones', (tester) async {
      await pumpLogin(tester, const Size(320, 640));
      expect(find.text('Sign in to BioSentinel'), findsOneWidget);
      expect(find.text('How we protect your password'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    testWidgets('create account shows live password rules and validation', (tester) async {
      await pumpLogin(tester, const Size(393, 851));
      await tester.tap(find.text('Create account').first);
      await tester.pump(const Duration(milliseconds: 300));
      expect(find.text('Create your account'), findsOneWidget);

      await tester.enterText(find.widgetWithText(TextFormField, 'Password'), 'abc');
      await tester.pump();
      expect(find.text('Very weak'), findsOneWidget);
      await tester.enterText(find.widgetWithText(TextFormField, 'Password'), strong);
      await tester.pump();
      expect(find.text('Very strong'), findsOneWidget);

      final submit = find.byType(CsButton);
      await tester.ensureVisible(submit);
      await tester.tap(submit);
      await tester.pump();
      expect(find.text('Enter your full name'), findsOneWidget);
      expect(find.text('Enter a valid email address'), findsOneWidget);
      // Mismatched passwords: both boxes are emptied and a notice explains why.
      expect(find.byKey(const ValueKey('password-mismatch')), findsOneWidget);
      expect(textOf(tester, 'Password'), isEmpty);
      expect(textOf(tester, 'Confirm password'), isEmpty);
      // The notice goes away as soon as the user types again.
      await tester.enterText(find.widgetWithText(TextFormField, 'Password'), strong);
      await tester.pump();
      expect(find.byKey(const ValueKey('password-mismatch')), findsNothing);
      expect(tester.takeException(), isNull);
    });

    testWidgets('switching between sign in and create account keeps the email', (tester) async {
      await pumpLogin(tester, const Size(393, 851));
      await tester.enterText(find.widgetWithText(TextFormField, 'Email address'), 'sam@example.com');
      await tester.enterText(find.widgetWithText(TextFormField, 'Password'), 'secret');
      await tester.tap(find.text('Create account').first);
      await tester.pump(const Duration(milliseconds: 300));
      expect(textOf(tester, 'Email address'), 'sam@example.com');
      expect(textOf(tester, 'Password'), isEmpty, reason: 'passwords never carry over');
      await tester.tap(find.text('Sign in').first);
      await tester.pump(const Duration(milliseconds: 300));
      expect(textOf(tester, 'Email address'), 'sam@example.com');
    });

    testWidgets('a failed sign-in clears the password and keeps the error until the user types', (tester) async {
      await pumpLogin(tester, const Size(393, 851));
      await tester.enterText(find.widgetWithText(TextFormField, 'Email address'), 'nobody@example.com');
      await tester.enterText(find.widgetWithText(TextFormField, 'Password'), 'Wrong-Pass-2026!');
      final submit = find.byType(CsButton);
      await tester.ensureVisible(submit);
      await tester.tap(submit);
      // Local accounts hash in an isolate: give it real time.
      for (var i = 0; i < 60 && find.textContaining(AuthRepository.wrongCredentials).evaluate().isEmpty; i++) {
        await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 100)));
        await tester.pump(const Duration(milliseconds: 50));
      }
      expect(find.textContaining(AuthRepository.wrongCredentials), findsOneWidget);
      expect(textOf(tester, 'Password'), isEmpty);
      await tester.enterText(find.widgetWithText(TextFormField, 'Password'), 'x');
      await tester.pump();
      expect(find.textContaining(AuthRepository.wrongCredentials), findsNothing);
    });

    testWidgets('forgot password asks for the email first', (tester) async {
      await pumpLogin(tester, const Size(393, 851));
      await tester.tap(find.byKey(const ValueKey('forgot-password')));
      await tester.pump();
      expect(find.textContaining('Enter your email address above'), findsWidgets);
      await tester.enterText(find.widgetWithText(TextFormField, 'Email address'), 'sam@example.com');
      await tester.tap(find.byKey(const ValueKey('forgot-password')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));
      // Local (offline) accounts cannot email a reset link and say so.
      expect(find.textContaining('Password reset needs an online account'), findsOneWidget);
    });
  });
}

String textOf(WidgetTester tester, String label) =>
    tester.widget<TextField>(find.descendant(of: find.widgetWithText(TextFormField, label), matching: find.byType(TextField))).controller!.text;
