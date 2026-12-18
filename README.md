
# MD-Gooey

## Access the Application

[Launch MD-Gooey](https://molecular-dynamics-gui.github.io/md-gooey/)

Loyola Marymount University
CMSI 4071 - Senior Project
Fall 2026

## Project Documentation

| Section | Document |
| --- | --- |
| 1.0–2.0 | [Project Proposal](1-02-Project-Proposal/Senior%20Project%20Proposal%20Remade.pdf) |
| 2.0 | [Project Proposal Slides](1-02-Project-Proposal/Senior%20Project%20Proposal%20Slides%20.pdf) |
| 4.0 | [Software Development Plan](04-Software-Development-Plan/SDP_Remade.pdf) |
| 5.0 | [Software Requirements Specification](05-Software-Requirements-Specification/SRS_Final_Remade.pdf) |
| 6.0 | [Software Design Description](06-Software-Design-Description/Software%20Design%20Description%20%283%29.pdf) |
| 6.3 | [Final User Manual](#final-user-manual) |
| 10.0 | [Testing and Integration Plan](10-Testing-and-Integration/MD-Gooey%20-%20Unit%20Test%20and%20Integration.pdf) |
| 11.0 | [Lessons Learned](11-Lessons-Learned/Lessons%20Learned.md) |
| 13.0 | [Reviewer Comments](13-Reviewer-Comments/) |
| 15.0 | [Frozen Codebase](15-Frozen-Codebase/) — MD-Gooey web interface, Neon database backend, and MD-Queuey simulation worker |

## Additional Deliverables

- [Final Project Report](Final-Delivery/MD-Gooey%20Final%20Project%20Report.pdf)
- [ABCDR Presentation](Final-Delivery/MD-Gooey%20ABCDR.pdf)
- [Project Poster](Presentations/Cahn_Hsiu_Martinez_Razo_Titouah_MD-GOOEY.pdf)
- [Written Status Reports](Status-Reports/)

## Source Code

- [MD-Gooey Source Repository](https://github.com/Molecular-Dynamics-GUI/md-gooey) ("dev" branch)
- [Original (Prod) Deployment](https://jacksoncahn.github.io/md-gooey/)
- [New (Dev) Deployment](https://jacksoncahn.github.io/md-gooey/dev)
- [Frozen Version of web app](https://github.com/jacksoncahn/md-gooey/tree/dev-test)
---

## 1.0 Introduction

### 1.1 Purpose of the User Manual

This user manual provides instructions for accessing, navigating, and operating MD-Gooey. It is designed to assist new and experienced users in creating, managing, and monitoring molecular dynamics simulations.

This manual provides step-by-step instructions, screenshots, example, and troubleshooting procedures to help users operate the application independently.

### 1.2 System Overview

MD-Gooey is a web-based molecular dynamics simulation management application developed for Dr. Alavi's research team at Loyola Marymount University(LMU).

The application simplifies the process of configuring, submitting, executing, and reviewing molecular dynamics simulations using GROMACS through a centralized graphical user interface(GUI).

Simulation executing is handled by a dedicated LMU workstation, reducing the need for researchers to install specialized simulation software or possess high-performance computing hardware on their personal devices.

### 1.3 Intended Audience

This manual is intended for:

- Molecular dynamics researchers.
- University faculty members.
- Undergraduate and graduate research students.
- Individual learning about molecular dynamics simulations
- New users of MD-Gooey

Although familiarity with molecular dynamics may be beneficial, users are not expected to have programming or command-line experience to operate the application.

## 2.0 System Requirements

Before using MD-Gooey, users should ensure their device meets the hardware and software requirements described below.

## 2.1 Hardware Requirements

MD-Gooey is designed to be accessible through a standard personal computer. Users do not need specialized computing hardware to execute molecular dynamics simulations.

Recommended hardware includes:
- A desktop or laptop computer.
- A monitor or built-in display
- A keyboard and mouse or trackpad
- A reliable internet connection
- A sufficient local storage if downloading simulation results.
All molecular dynamics simulations are processed on a dedicated LMU workstation.Users are not required to have a dedicated graphics processing unit (GPU) or high-performace processor to execute simulations.

### 2.2 Software Requirements

Users will need the follow software to acces MD-Gooey:

- A modern operating system, such as Windows,macOS, or Linux.
- a modern web browser, such as:
    - Google Chrome
    - Mozilla FireFox
    - Microsoft Edge
    - Safari
- JavaScript enabled in the web browser.
- WebGL support for interactive 3D protein visualization.

MD-Gooey operates directly within the user's web browser. 
No additional software installation is requiredfor normal use.

Users do not need to install GROMACS, Python, PostgreSQL, Node.js, or other software used by the underlying system.

### 2.3 Account and Access requirements

Users must have a registered MD-Gooey account to access authenticated features, including saving and managing their personal simulations.

Users should ensure that they have:

- A valid email address for account registration.
- Their registered account credentials.
- An active internet connection when acessing the application

### 2.4 Simulation Execution Requirements

MD-Gooey uses a dedicated LMU workstation to process molecular dynamics simulations remotely.

The availability of simulation executing depends on the operational status of the workstation and its supporting services.

Users do not need to configure, operate, or maintain the workstation themselves. These responsibilities are handled by authorized system administrators.

## 3.0 Installation and Getting Started

MD-Gooey is a web-based application that can be accessed directly through a supported web browser. Users are not required to download or install additional software before using the application.

### 3.1 Accessing MD-Gooey

To access Md-Gooey, follow these steps:

1. Turn on your computer and ensure that it is connected to the internet.
2. Open a supported web browser.
3. Enter the MD-Gooey website address into the browser's address bar.
4. Press the Enter or Return key on your keyboard.
5. Wait for the MD-Gooey homepage to load

**Application URL:** [Launch MD-Gooey](https://molecular-dynamics-gui.github.io/md-gooey/)

![MD-Gooey Homepage](docs/screenshots/homepage.png)

*Figure 1: MD-Gooey homepage.*

Users may bookmark the website in their browser for easier access in the future.

### 3.2 Starting the Application

MD-Gooey starts automatically when the website is opened in a supported web browser.

Once the homepage has loaded, users can navigate through the available application features. Certain features, such as saving and managing personal simulations, require users to sign in to their account.

Instructions for creating an account and signing in are provided in Section 4.0.

### 3.3 Stopping the Application

To stop using MD-Gooey, follow these steps:

1. Save any simulation configurations that you wish to keep.
2. Sign out of your account if you are currently signed in
3. Close the browser tab by clicking the X located on the tab displaying MD-Gooey.

Closing the application does not stop simulations that have already been successfully submitted to the LMU workstation.

Users should ensure that any unsaved work is saved before closing the application to prevent potential data loss

### 3.4. Uninstallation

Because MD-Gooey operates entirely through a web browser, no software is installed on the user's personal computer during normal use.

As a result, no uninstallation procedure is required.

If users no longer wish to access MD-Gooey, they may:

1. Sign out of their account
2. Close the MD-Gooey browser tab.
3. Remove any saved bookmarks associated with MD-Gooey
4. Delete any locally downloaded simulation files that are no longer needed.

These actions do not delete the user's account or simulation records stored within MD-Gooey.

## 4.0 User Account Management

MD-Gooey provides user authentication to allow researchers to securely access and manage their personal simulations.

Users must be signed in to save, edit, delete, and retrieve their personal simulation records.

## 4.1 Creating an Account

New users must create an account before accessing authenticated features.

To create an account, follow these steps:

1. Navigate to the MD-Gooey homepage.
2. Select the sign-in option in the navigation bar.
3. Select the account registration option.
4. Enter the requested account information, including your email address and password.
5. Submit the registration form.
6. Follow any additonal instructions displayed on the screen.

Once registration is successful, users can access their account using their registered credentials.

### 4.2 Signing in

Returning users can access their accounts by following these steps:

1. Open the Gooey website
2. Select the sign-in option in the navigation bar.
3. Enter your registered email address.
4. Enter your password
5. Selected the sign-in button.

Once successfully authenticated, the application will display the user's account information and provide access to the My Simulations page.
![Sign In Page](docs/screenshots/Log-in.jpeg)

*Figure3: MD-Gooey sign-in page.*

If authentication is unsuccessful, verify that your email address and password have been entered correctly before attempting to sign in again.

### 4.3 Signing out

Users should sign out when they have finished using MD-Goeey, particularly when accessing the application from a shared or public computer.

To sign out:

1. Save any simulation configurations that you wish to keep.
2. Locate the sign-out option in the navigation bar.
3. Select the sign-out option.
4. Verify that the application no longer displays your authenticated account information.

Signing out does not delete previously saved simulations or cancel successfully submitted simulation requests.

### 4.4 Account Security

To help protect your account and simulation data, follow these recommended practices:

- Use a strong and unique password
- Do not share your account credentials with others.
- Sign out when using a shared or public computer.
- Do not leave an authenticated session unattended.
- Contact technical support if you suspect unauthorized access to your account.

### 5.0 Creating a Simulation

MD-Gooey allows users to configure molecular dynamics simulations through a graphical interface without manually writing GROMACS commands or simulation scripts.

### 5.1 Starting a New Simulation

To create a new simulation:

1. Open the MD-Gooey website.
2. Sign in to your account if you wish to save your simulation.
3. Navigate to the simulation creation interface.
4. Begin entering the required simulation information.
5. Follow the instructions provide throughout the simulation creation process.

### 5.2 Configuring Simulation Parameters

Users can customize simulation parameters according to their research objectives.

Depending on the selected simulation configuration, users may be required to provide information related to:


- Protein or molecular structure.
- Simulation environment.
- Temperature and pressure.
- Simulation duration.
- Molecular interactions.
- Additional simulation parameters.

Users should carefully review their selected parameters before proceeding.

Incorrect simulation parameters may produce unexpected results or cause the simulation to fail during execution.

![Simulation Configuration](docs/screenshots/simulation-workflow.jpeg)

*Figure 4: MD-Gooey simulation configuration interface.*

### 5.3 Saving a Simulation

Users can save their simulation configurations to their MD-Gooey account for future access.

To save a simulation:

1. Complete the required simulation configuration.
2. Review the entered information
3. Select the option to save the simulation
4. Sign in if prompted by the application.
5. Confirm that the simulation has been saved.

Saved simulations can be accessed through the My Simulations page.

# 5.4 Submitting a Simulation

Once a simulation has been configured, users can submit it for execution on the dedicated LMU workstation

Before submitting a simulation:

1. Verify that all required parameters are complete.
2. Review the selected molecular structure.
3. Confirm that the configuration meets your research
   objectives.
4. Submit the simulation through the application.
5. Navigate to the My Simulations page to monitor
   its status.

Submitted simulations are processed through the
MD-Gooey simulation management system.

Execution time may vary depending on the complexity
of the simulation, available computing resources,
and the number of simulations waiting to be processed.

Users do not need to manually execute GROMACS commands
on their personal computers.

## 6.0 Managing Simulations

MD-Gooey provides a centralized My Simulations page where
authenticated users can access and manage their previously
saved and submitted simulations.

### 6.1 Accessing My Simulations

To access your saved simulations:

1. Open the MD-Gooey website.
2. Sign in to your account.
3. Locate the My Simulations option in the navigation bar.
4. Select My Simulations to view your saved simulations.

The My Simulations page displays simulations associated
with the currently authenticated user's account.

![My Simulations Page](docs/screenshots/my-simulations.jpeg)

*Figure 4: MD-Gooey My Simulations page.*

### 6.2 Viewing Simulation Details

Users can review the configuration, execution status,
and generated GROMACS script of their previously saved
simulations.

To view a simulation:

1. Navigate to the My Simulations page.
2. Locate the simulation you wish to review.
3. Click on the desired simulation card.
4. Review the simulation name, creation date, and execution status.
5. Review the simulation configuration parameters.
6. Scroll down to view the generated GROMACS script.

Users can also select the **Edit Simulation** button
in the upper-right corner to modify the simulation
configuration.

![Simulation Details](docs/screenshots/simulation-details.png)

*Figure 5: MD-Gooey simulation details interface displaying
configuration parameters and the generated GROMACS script.*


### 6.3 Editing Simulations

Users can modify saved simulation configurations to
adjust parameters according to their research objectives.

To edit a simulation:

1. Navigate to the My Simulations page.
2. Locate the simulation you wish to modify.
3. Select the available editing option.
4. Update the desired simulation parameters.
5. Review your changes.
6. Save the updated simulation configuration.

Users should review all modified parameters before
submitting the updated simulation for execution.

### 6.4 Deleting Simulations

Users can remove simulations that are no longer needed.

To delete a simulation:

1. Navigate to the My Simulations page.
2. Locate the simulation you wish to remove.
3. Select the available deletion option.
4. Confirm the deletion if prompted.
5. Verify that the simulation has been removed from
   the My Simulations page.

Users should download or preserve any important results
before deleting a simulation.

Deleting a simulation record should not be assumed to
cancel an actively running simulation.

### 6.5 Understanding Simulation Statuses

MD-Gooey provides simulation status information to help
users monitor the progress of their simulations.

| Status | Description |
| --- | --- |
| Incomplete | The simulation configuration or processing is not yet complete. |
| Queued | The simulation is waiting for execution. |
| Running | The simulation is currently being processed by the workstation. |
| Complete | The simulation has successfully finished executing. |
| Failed | An error occurred during simulation execution. |

Simulation execution times may vary depending on the
complexity of the simulation, available computing resources,
and the number of pending simulation requests.

If a simulation fails, users should review any available
error information and verify their simulation parameters.

If the problem persists, refer to Section 9.0,
Troubleshooting, or contact technical support.

## 7.0 Simulation Results

MD-Gooey allows users to access the results of their
completed molecular dynamics simulations through the
web application.

Simulation results are generated by GROMACS on the
dedicated LMU workstation and processed for retrieval
through MD-Gooey.

### 7.1 Viewing Simulation Results

To view the results of a completed simulation:

1. Open the MD-Gooey website.
2. Sign in to your account.
3. Navigate to the My Simulations page.
4. Locate a simulation with a Complete status.
5. Select the simulation to view its details.
6. Review the available simulation results.

The information displayed may vary depending on the
simulation configuration and the output generated
during execution.

### 7.2 Retrieving Simulation Results

Users can retrieve available simulation results for
further analysis and research.

To retrieve simulation results:

1. Navigate to the My Simulations page.
2. Select a completed simulation.
3. Locate the available simulation outputs.
4. Select the appropriate retrieval or download option,
   if available.
5. Save the downloaded files to a designated location
   on your computer.

Users should organize and maintain copies of important
simulation results for future reference.

### 7.3 Understanding Simulation Results

Simulation results provide information about the
behavior of the molecular system throughout the
simulation.

The interpretation of these results depends on the
simulation parameters, molecular structure, and
research objectives.

Users should verify that the simulation completed
successfully before using its results for research
or further analysis.

### 7.4 Unavailable Simulation Results

Simulation results may be unavailable for several reasons:

- The simulation is still waiting in the queue.
- The simulation is currently running.
- An error occurred during execution.
- The results have not yet been processed.
- A temporary connection or service issue has occurred.

If simulation results are unavailable, check the current
simulation status and refresh the page.

If the issue persists after the simulation has completed,
refer to Section 9.0, Troubleshooting, or contact
technical support.

## 8.0 Protein Visualization

MD-Gooey provides a protein visualization feature that
allows users to examine three-dimensional (3D) molecular
structures through the web application.

This feature helps researchers better understand the
structure and organization of proteins before performing
molecular dynamics simulations.

### 8.1 Accessing the Protein Visualizer

To access the protein visualizer:

1. Open the MD-Gooey website.
2. Navigate to the protein visualization page.
3. Select or enter the desired protein structure.
4. Wait for the molecular structure to load.

### 8.2 Selecting a Protein Structure

Protein structures can be identified using information
from the Protein Data Bank (PDB), a repository containing
three-dimensional structural data for biological molecules.

To visualize a protein:

1. Locate the protein selection interface.
2. Enter or select the desired protein identifier.
3. Confirm your selection.
4. Wait for the protein structure to appear.

Users should verify that the selected protein corresponds
to their intended molecular system.

### 8.3 Interacting with the Protein Model

The protein visualizer allows users to examine molecular
structures from different perspectives.

Available interactions may include:

- Rotating the molecular structure.
- Zooming in to examine structural details.
- Zooming out to view the complete structure.
- Adjusting the viewing position.

These interactions allow users to explore the molecular
structure without modifying the underlying protein data.

### 8.4 Understanding Protein Visualization

Protein visualization provides a graphical representation
of a molecular structure.

Researchers can use this feature to examine the shape,
organization, and structural characteristics of a protein
before configuring a simulation.

Viewing a protein structure does not automatically
create or execute a molecular dynamics simulation.

To create and submit a simulation, refer to Section 5.0,
Creating a Simulation.

### 8.5 Troubleshooting Protein Visualization

If a protein structure does not load:

1. Verify that the selected protein identifier is correct.
2. Check your internet connection.
3. Refresh the web page and try again.
4. Ensure that your web browser supports 3D graphics.
5. Contact technical support if the problem persists.

Larger molecular structures may require additional
loading time.

## 9.0 Troubleshooting

This section provides solutions to common problems that
users may encounter while operating MD-Gooey.

Users should attempt the recommended troubleshooting
procedures before contacting technical support.

### 9.1 Website Does Not Load

If the MD-Gooey website does not load:

1. Verify that your computer is connected to the internet.
2. Confirm that the website address is correct.
3. Refresh the page using your browser's refresh button.
4. Try accessing the application using another supported
   web browser.
5. If the problem persists, contact technical support.

### 9.2 Unable to Sign In

If you are unable to access your account:

1. Verify that your email address is entered correctly.
2. Check that your password is correct.
3. Ensure that Caps Lock is not enabled.
4. Confirm that you have previously registered an account.
5. Attempt to sign in again.

If you continue experiencing authentication problems,
contact technical support.

### 9.3 Unable to Save a Simulation

If a simulation cannot be saved:

1. Verify that you are signed in to your account.
2. Ensure that all required simulation parameters have
   been entered.
3. Check for any displayed error messages.
4. Verify that your internet connection is active.
5. Attempt to save the simulation again.

Avoid closing or refreshing the page until your
simulation configuration has been successfully saved.

### 9.4 Simulation Remains Queued

Simulations may remain in the queue when the LMU
workstation is processing other requests or when
computing resources are temporarily unavailable.

If a simulation remains queued:

1. Check the current simulation status.
2. Allow additional time for the simulation to begin.
3. Refresh the My Simulations page to check for updates.
4. Contact technical support if the simulation remains
   queued for an unusually long period.

Avoid submitting duplicate simulation requests.

### 9.5 Simulation Execution Failed

A simulation may fail because of invalid parameters,
execution errors, or temporary workstation problems.

If a simulation fails:

1. Navigate to the My Simulations page.
2. Select the failed simulation.
3. Review any available error information.
4. Verify the molecular structure and simulation parameters.
5. Correct any identified configuration problems.
6. Resubmit the simulation when appropriate.

If the simulation continues to fail, contact technical
support and provide the simulation details.

### 9.6 Simulation Results Are Unavailable

If simulation results are not displayed:

1. Verify that the simulation has completed.
2. Check your internet connection.
3. Refresh the My Simulations page.
4. Open the simulation details again.
5. Contact technical support if the results remain
   unavailable.

### 9.7 Protein Visualizer Does Not Load

If the protein visualizer does not display a molecular
structure:

1. Verify that the protein identifier is correct.
2. Ensure that your browser supports interactive
   three-dimensional graphics.
3. Check your internet connection.
4. Refresh the page and attempt to load the protein again.
5. Try another supported web browser.

If the problem persists, contact technical support.

### 9.8 Reporting an Unresolved Problem

If the troubleshooting procedures above do not resolve
the issue, users should collect the following information
before contacting technical support:

- A description of the problem.
- The date and approximate time the problem occurred.
- The web browser and operating system being used.
- The affected simulation name or identifier, if applicable.
- Any displayed error messages.
- Screenshots demonstrating the problem.
- The steps taken before the problem occurred.

Providing this information helps technical support
identify and resolve the issue more efficiently.

Users should never include passwords or other sensitive
account credentials when reporting a problem.

Refer to Section 10.0, Technical Support, for additional
assistance.
## 10.0 Technical Support

Technical support is available to assist users who
experience problems while accessing or operating MD-Gooey.

Before requesting assistance, users should review
Section 9.0, Troubleshooting, to determine whether
the issue can be resolved independently.

### 10.1 Contacting Technical Support

Users may contact the appropriate support personnel
for assistance with the following issues:

- Account registration and authentication problems.
- Website accessibility issues.
- Simulation submission errors.
- Simulation execution failures.
- Missing or unavailable simulation results.
- Protein visualization issues.
- Other unexpected application behavior.

The appropriate support contact may depend on the
nature of the issue.

| Support Category | Contact | Contact Method |
| --- | --- | --- |
| Application and software issues | MD-Gooey Development Team | [GitHub Issues](https://github.com/Molecular-Dynamics-GUI/md-gooey/issues) |
| Research and simulation questions | Dr. Alavi | Contact your research supervisor |
| Workstation and infrastructure issues | LMU Information Technology Services (ITS) | [servicedesk@lmu.edu](mailto:servicedesk@lmu.edu) |

#### Additonal Support Resources

- **Github Repository:** [MD-Gooey](https://github.com/Molecular-Dynamics-GUI/md-gooey)
- **ITS Service Desk Phone** (310) 338-7777
-**ITS Website:** [LMU ITS service Desk](https://its.lmu.edu/gethelp/itsservicedesk/)

Users should review the troubleshooting procedures in Section 9.0 before requesting technical assistance.

When reporting issues through github, users should avoid publicly sharing sensitive account information or confidential research data.

### 10.2 Reporting Software Issues

When reporting a software issue, users should provide
as much relevant information as possible.

A support request should include:

- A brief description of the issue.
- The feature or page affected.
- The steps required to reproduce the problem.
- The expected behavior.
- The actual behavior.
- Any displayed error messages.
- Relevant screenshots.

Users should not include passwords, authentication
tokens, or other sensitive account information.

### 10.3 Requesting New Features

Users are encouraged to provide feedback and suggest
improvements to MD-Gooey.

Feature requests should include:

- A description of the requested feature.
- The purpose of the feature.
- How the feature would improve the research workflow.
- Any relevant examples or additional information.

Feedback may be used to guide future development
and improvements to the application.

### 10.4 Future Maintenance

MD-Gooey is designed to support continued development
and maintenance beyond its initial release.

The project's source code, technical documentation,
and development history are maintained within the
project's GitHub repository.

These resources are intended to assist future developers
in resolving software issues, maintaining system
functionality, updating dependencies, and implementing
additional features as research requirements evolve.
## Appendix A: Glossary and Acronyms

This appendix provides definitions of common terms and
abbreviations used throughout the MD-Gooey application
and user manual.

### A.1 Glossary

| Term | Definition |
| --- | --- |
| Authentication | The process of verifying a user's identity before granting access to their account. |
| Browser | A software application used to access websites and web-based applications. |
| Checkpoint | A saved state of a simulation that may allow execution to resume after an interruption. |
| Daemon | A background program that performs tasks automatically without direct user interaction. |
| Database | An organized collection of information used to store accounts, simulations, and results. |
| GROMACS | Software used to perform molecular dynamics simulations. |
| MD-Gooey | The user-facing web application used to create and manage molecular dynamics simulations. |
| MD-GooPI | The backend service responsible for storing and retrieving simulation and user data. |
| MD-Queuey | The background program responsible for retrieving, queuing, and executing simulation requests. |
| Molecular Dynamics | A computational method used to study the movement and interactions of atoms and molecules over time. |
| Parameter | A configurable value that determines how a simulation is performed. |
| Protein Structure | The three-dimensional arrangement of atoms within a protein. |
| Queue | A collection of simulation requests waiting to be executed. |
| Simulation | A computational representation of a molecular system and its behavior over time. |
| Simulation Results | Information and output generated during simulation execution. |
| Visualizer | An interactive tool used to display and examine molecular structures. |
| Workstation | A high-performance computer used to execute molecular dynamics simulations. |

### A.2 Acronyms and Abbreviations

| Acronym | Full Name |
| --- | --- |
| 3D | Three-Dimensional |
| API | Application Programming Interface |
| CPU | Central Processing Unit |
| GPU | Graphics Processing Unit |
| GUI | Graphical User Interface |
| ITS | Information Technology Services |
| LMU | Loyola Marymount University |
| MD | Molecular Dynamics |
| PDB | Protein Data Bank |
| RAM | Random Access Memory |
| UI | User Interface |
| URL | Uniform Resource Locator |
| UX | User Experience |
| WebGL | Web Graphics Library |

---

**MD-Gooey — User Manual**

Developed at Loyola Marymount University

CMSI 4071 — Senior Project

Fall 2026
